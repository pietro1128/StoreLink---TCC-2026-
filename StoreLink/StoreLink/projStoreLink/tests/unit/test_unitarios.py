"""
Testes UNITÁRIOS do StoreLink  (arquivo único: não precisa de conftest.py).

Cada teste verifica uma parte pequena do sistema isoladamente: uma função de validação,
uma função de serviço ou UMA view (a função que responde a uma tela/formulário).

Só usamos o que os slides "Pytest com Testes Unitários" ensinam:
  • funções que começam com test_ (uma por caso: normal, inválido, vazio, limite...);
  • assert  → verifica o resultado;
  • pytest.raises()  → verifica se uma exceção aconteceu;
  • rodar com:  pytest -v
"""
import io
import json
import re
import tempfile
from decimal import Decimal
from urllib.parse import urlparse

import pytest
import requests
from django.conf import settings
from django.contrib.auth.hashers import check_password
from django.contrib.messages.storage.fallback import FallbackStorage
from django.contrib.sessions.backends.db import SessionStore
from django.contrib.staticfiles import finders
from django.core import mail
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.http import Http404
from django.test import RequestFactory
from django.urls import resolve, reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from requests import ConnectionError as SemInternet, Timeout

import AppStoreLink.services as services
from AppStoreLink import views
from AppStoreLink.models import (
    FOTO_LADO_MAXIMO, FOTO_TAMANHO_MAXIMO, Avaliacao, Endereco, Loja, LojaFavoritas, Produto, Servico, Usuario,
    caminho_foto_usuario, validar_foto,
)
from AppStoreLink.services import CepInvalido, CepNaoEncontrado, ServicoCepIndisponivel, consultar_cep, limpar_cep
from AppStoreLink.views import _eh_dono, _validar_nome_preco


# O banco de dados de teste precisa ser liberado (o pytest-django bloqueia por padrão). Esta única linha vale
# para TODOS os testes deste arquivo.
pytestmark = pytest.mark.django_db

# Configurações só para os testes (mudar aqui não mexe no seu projeto):
settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]   # senha rápida (a padrão é lenta de propósito)
settings.MEDIA_ROOT = tempfile.mkdtemp()                                        # fotos enviadas nos testes vão para uma pasta temporária


# ============================================================================================ #
#  DADOS E AJUDANTES (funções comuns que os testes chamam)
# ============================================================================================ #
CATEGORIAS = [
    "Alimentos", "Moda", "Esportes", "Construção", "Saúde",
    "Pets", "Ambiente", "Tecnologia", "Beleza", "Outros",
]
SENHA_VALIDA = "Senha123"


def mensagens(response):
    """Lista os textos das mensagens (messages.error/success) geradas na requisição."""
    from django.contrib.messages import get_messages
    return [str(m) for m in get_messages(response.wsgi_request)]


def criar_categorias():
    """As 10 categorias. get_or_create evita duplicar o que a migração 0002 já criou."""
    from AppStoreLink.models import Categoria
    return {n: Categoria.objects.get_or_create(tipo_categoria=n)[0] for n in CATEGORIAS}


def criar_usuario():
    """A Maria: é quem fica 'logada' nos testes."""
    from django.contrib.auth.hashers import make_password
    return Usuario.objects.create(
        nome="Maria", sobrenome="Silva", email="maria@gmail.com",
        senha=make_password(SENHA_VALIDA), cpf="12345678901", telefone="11999998888",
    )


def criar_outro_usuario():
    """O João: serve de 'outra pessoa' nos testes de dono."""
    from django.contrib.auth.hashers import make_password
    return Usuario.objects.create(
        nome="João", sobrenome="Souza", email="joao@gmail.com",
        senha=make_password(SENHA_VALIDA), cpf="10987654321",
    )


def criar_loja(dono):
    """A Padaria Central, que pertence a `dono`."""
    categorias = criar_categorias()
    endereco = Endereco.objects.create(rua="Rua das Flores", numero_estabelecimento="100", cep="01001000")
    return Loja.objects.create(
        nome_loja="Padaria Central", email_loja="padaria@gmail.com", telefone_loja="11911112222",
        cnpj="12345678000199", link="https://padaria.example.com",
        id_endereco=endereco, id_categoria=categorias["Alimentos"], id_dono=dono,
    )


def criar_produto(loja):
    """O Pão Francês, vendido por `loja`."""
    categorias = criar_categorias()
    return Produto.objects.create(
        nome_produto="Pão Francês", preco=Decimal("1.50"), descricao="Pão quentinho",
        id_loja=loja, id_categoria=categorias["Alimentos"],
    )


def criar_servico(loja):
    """A Entrega Express, oferecida por `loja`."""
    return Servico.objects.create(
        nome_servico="Entrega Express", preco=Decimal("9.90"), descricao="Entrega em 30 min", id_loja=loja,
    )


def gerar_imagem(nome="foto.png", formato="PNG", tamanho=(20, 20)):
    """Cria uma imagem de verdade, em memória, pronta para 'enviar' num formulário."""
    from PIL import Image
    buffer = io.BytesIO()
    Image.new("RGB", tamanho, "red").save(buffer, format=formato)
    return SimpleUploadedFile(nome, buffer.getvalue(), content_type=f"image/{formato.lower()}")


# ---- ViaCEP falso: nunca chamamos a internet de verdade nos testes ---- #
class RespostaFalsa:
    """Imita o objeto que requests.get() devolve."""

    def __init__(self, status_code=200, corpo=None, json_invalido=False):
        self.status_code = status_code
        self._corpo = corpo
        self._json_invalido = json_invalido

    def json(self):
        if self._json_invalido:
            raise ValueError("não é JSON")
        return self._corpo


CORPO_VIACEP_SP = {
    "cep": "01001-000", "logradouro": "Praça da Sé", "complemento": "lado ímpar",
    "bairro": "Sé", "localidade": "São Paulo", "uf": "SP",
}
API_DO_CEP = {}     # o que o ViaCEP falso responde agora; vazio = responde com sucesso (Praça da Sé)


def api_cep_responde(resposta=None, erro=None):
    """Escolhe o que o ViaCEP falso responde na PRÓXIMA chamada de view (depois volta ao padrão)."""
    API_DO_CEP.update(resposta=resposta, erro=erro)


def viacep_falso(url, timeout=None):
    if API_DO_CEP.get("erro") is not None:
        raise API_DO_CEP["erro"]
    if API_DO_CEP.get("resposta") is not None:
        return API_DO_CEP["resposta"]
    return RespostaFalsa(200, CORPO_VIACEP_SP)


services.requests.get = viacep_falso    # a partir daqui, consultar_cep() nunca sai para a internet


# ============================================================================================ #
#  AJUDANTES PARA CHAMAR UMA VIEW DIRETO (funções comuns, sem nada de especial do pytest)
# ============================================================================================ #
# Uma view é uma função: recebe a requisição (request) e devolve a resposta. Para testá-la sozinha
# basta montar uma requisição de mentira e chamar a função, como o slide faz com soma(2, 3).
fabrica_de_requisicoes = RequestFactory()
CONTEXTO = {}   # o que a view mandou para o template (nome do template e variáveis)


def nova_sessao():
    """Sessão vazia: quem a usa é um visitante, sem login."""
    return SessionStore()


def sessao_logada(usuario):
    """Sessão de quem fez login. O projeto guarda o id do usuário em session['usuario_id']."""
    sessao = SessionStore()
    sessao["usuario_id"] = usuario.pk    # .pk serve qualquer que seja o nome da chave primária de Usuario
    return sessao


def chamar_view(view, metodo, dados, sessao, extras, url):
    if metodo == "POST":
        requisicao = fabrica_de_requisicoes.post("/", dados or {}, **(extras or {}))
    else:
        requisicao = fabrica_de_requisicoes.get("/", dados or {}, **(extras or {}))
    requisicao.session = sessao if sessao is not None else SessionStore()
    requisicao._messages = FallbackStorage(requisicao)      # onde a view guarda messages.error/success

    # Guarda o contexto que a view manda para o template, trocando o render por um que anota e repassa.
    render_verdadeiro = views.render

    def render_que_anota_o_contexto(req, template, contexto=None, *args, **kwargs):
        CONTEXTO["_template"] = template
        CONTEXTO.update(contexto or {})
        return render_verdadeiro(req, template, contexto, *args, **kwargs)

    CONTEXTO.clear()
    views.render = render_que_anota_o_contexto
    try:
        resposta = view(requisicao, **url)
    finally:
        views.render = render_verdadeiro
        API_DO_CEP.clear()                  # o ViaCEP falso volta a responder com sucesso

    resposta.wsgi_request = requisicao                      # usado por mensagens(resposta)
    resposta.context = dict(CONTEXTO)
    resposta.json = lambda: json.loads(resposta.content)    # para as respostas JsonResponse
    return resposta


def abrir_pagina(view, dados=None, sessao=None, extras=None, **url):
    """Chama a view como um GET (abrir a página). `dados` vira a query string; `url` são os argumentos da rota."""
    return chamar_view(view, "GET", dados, sessao, extras, url)


def enviar_formulario(view, dados=None, sessao=None, extras=None, **url):
    """Chama a view como um POST (enviar um formulário)."""
    return chamar_view(view, "POST", dados, sessao, extras, url)


# ----------------------------- limpar_cep ---------------------------------- #
def test_limpar_cep_com_hifen():
    resultado = limpar_cep("01001-000")
    assert resultado == "01001000"


def test_limpar_cep_com_pontos_e_hifen():
    resultado = limpar_cep("01.001-000")
    assert resultado == "01001000"


def test_limpar_cep_com_espacos():
    resultado = limpar_cep("  01001000 ")
    assert resultado == "01001000"


def test_limpar_cep_so_letras_vira_vazio():
    resultado = limpar_cep("abc")
    assert resultado == ""


def test_limpar_cep_none_vira_vazio():
    resultado = limpar_cep(None)
    assert resultado == ""


# ---------------- ajudante: consultar_cep() sem acessar a internet ---------------- #
# consultar_cep() chama o ViaCEP pela internet. Para testar SÓ a nossa função, trocamos o
# requests.get por um falso (que devolve `resposta` ou levanta `erro`) e depois devolvemos o verdadeiro.
CHAMADAS = []   # guarda (url, timeout) de cada chamada que a função tentou fazer


def consultar_com_api_falsa(cep, resposta=None, erro=None):
    CHAMADAS.clear()

    def get_falso(url, timeout=None):
        CHAMADAS.append((url, timeout))
        if erro is not None:
            raise erro
        return resposta

    get_verdadeiro = services.requests.get
    services.requests.get = get_falso
    try:
        return consultar_cep(cep)
    finally:
        services.requests.get = get_verdadeiro


# ------------------------------- CT-010 ------------------------------------ #
def test_ct010_cep_valido_devolve_endereco_preenchido():
    """CT-010: CEP válido → o serviço devolve rua, bairro, cidade e UF vindos da API."""
    resultado = consultar_com_api_falsa("01001-000", RespostaFalsa(200, CORPO_VIACEP_SP))

    assert resultado == {
        "cep": "01001000",          # só dígitos
        "rua": "Praça da Sé",
        "complemento": "lado ímpar",
        "bairro": "Sé",
        "cidade": "São Paulo",
        "uf": "SP",
    }


def test_ct010_consulta_a_url_certa_do_viacep():
    """CT-010: garante que a URL chamada é a do ViaCEP com o CEP só em dígitos."""
    consultar_com_api_falsa("01001-000", RespostaFalsa(200, CORPO_VIACEP_SP))

    assert CHAMADAS == [("https://viacep.com.br/ws/01001000/json/", services.TIMEOUT_SEGUNDOS)]


# ------------------------------- CT-011 ------------------------------------ #
def conferir_cep_malformado_e_barrado(cep):
    """CT-011: formato inválido (≠ 8 dígitos) → CepInvalido, e a API nem é consultada."""
    with pytest.raises(CepInvalido):
        consultar_com_api_falsa(cep, RespostaFalsa(200, CORPO_VIACEP_SP))
    assert CHAMADAS == []   # a API não deveria ser chamada para um CEP malformado


def test_ct011_cep_curto_e_barrado_sem_chamar_a_api():
    conferir_cep_malformado_e_barrado("123")


def test_ct011_cep_vazio_e_barrado_sem_chamar_a_api():
    conferir_cep_malformado_e_barrado("")


def test_ct011_cep_com_letras_e_barrado_sem_chamar_a_api():
    conferir_cep_malformado_e_barrado("abcdefgh")


def test_ct011_cep_com_digitos_demais_e_barrado_sem_chamar_a_api():
    conferir_cep_malformado_e_barrado("0100100000")


def test_ct011_cep_inexistente_levanta_cep_nao_encontrado():
    """CT-011: o ViaCEP responde 200 com {"erro": "true"} quando o CEP não existe."""
    with pytest.raises(CepNaoEncontrado):
        consultar_com_api_falsa("99999999", RespostaFalsa(200, {"erro": "true"}))


def test_ct011_erro_booleano_tambem_e_tratado():
    with pytest.raises(CepNaoEncontrado):
        consultar_com_api_falsa("99999999", RespostaFalsa(200, {"erro": True}))


def test_ct011_status_400_da_api_vira_cep_invalido():
    with pytest.raises(CepInvalido):
        consultar_com_api_falsa("01001000", RespostaFalsa(400, {}))


def test_ct011_erro_429_da_api_vira_servico_indisponivel():
    with pytest.raises(ServicoCepIndisponivel):
        consultar_com_api_falsa("01001000", RespostaFalsa(429, {}))


def test_ct011_erro_500_da_api_vira_servico_indisponivel():
    with pytest.raises(ServicoCepIndisponivel):
        consultar_com_api_falsa("01001000", RespostaFalsa(500, {}))


def test_ct011_erro_503_da_api_vira_servico_indisponivel():
    with pytest.raises(ServicoCepIndisponivel):
        consultar_com_api_falsa("01001000", RespostaFalsa(503, {}))


def test_ct011_sem_internet_vira_servico_indisponivel():
    with pytest.raises(ServicoCepIndisponivel):
        consultar_com_api_falsa("01001000", erro=SemInternet())


def test_ct011_timeout_vira_servico_indisponivel():
    with pytest.raises(ServicoCepIndisponivel):
        consultar_com_api_falsa("01001000", erro=Timeout())


def test_ct011_resposta_que_nao_e_json_vira_servico_indisponivel():
    with pytest.raises(ServicoCepIndisponivel):
        consultar_com_api_falsa("01001000", RespostaFalsa(200, json_invalido=True))


def test_ct011_json_que_nao_e_dicionario_vira_servico_indisponivel():
    with pytest.raises(ServicoCepIndisponivel):
        consultar_com_api_falsa("01001000", RespostaFalsa(200, ["lista", "inesperada"]))


# --------------------------- validar_foto (CT-013 / CT-051) ----------------- #
def conferir_foto_aceita(nome, formato):
    resultado = validar_foto(gerar_imagem(nome, formato))
    assert resultado is None   # não levantou erro


def test_ct051_foto_png_e_aceita():
    conferir_foto_aceita("foto.png", "PNG")


def test_ct051_foto_jpg_e_aceita():
    conferir_foto_aceita("foto.jpg", "JPEG")


def test_ct051_foto_jpeg_e_aceita():
    conferir_foto_aceita("foto.jpeg", "JPEG")


def test_ct051_foto_webp_e_aceita():
    conferir_foto_aceita("foto.webp", "WEBP")


def test_ct051_extensao_em_maiusculas_tambem_vale():
    conferir_foto_aceita("FOTO.PNG", "PNG")


def test_ct051_foto_acima_de_2mb_e_recusada():
    arquivo = SimpleUploadedFile("grande.png", b"x" * (FOTO_TAMANHO_MAXIMO + 1))
    with pytest.raises(ValidationError) as erro:
        validar_foto(arquivo)
    assert "2 MB" in str(erro.value)


def conferir_extensao_recusada(nome):
    with pytest.raises(ValidationError) as erro:
        validar_foto(SimpleUploadedFile(nome, b"qualquer coisa"))
    assert "Formato não permitido" in str(erro.value)


def test_ct051_extensao_pdf_e_recusada():
    conferir_extensao_recusada("documento.pdf")


def test_ct051_extensao_gif_e_recusada():
    conferir_extensao_recusada("foto.gif")


def test_ct051_extensao_bmp_e_recusada():
    conferir_extensao_recusada("foto.bmp")


def test_ct051_arquivo_sem_extensao_e_recusado():
    conferir_extensao_recusada("foto")


def test_ct051_texto_renomeado_para_jpg_e_recusado():
    """O conteúdo é conferido de verdade: um .txt renomeado para .jpg não passa."""
    with pytest.raises(ValidationError) as erro:
        validar_foto(SimpleUploadedFile("falsa.jpg", b"isto e so texto"))
    assert "não é uma imagem válida" in str(erro.value)


def test_ct051_formato_real_diferente_da_extensao_e_recusado():
    """GIF verdadeiro com extensão .png: extensão ok, mas o formato real não é permitido."""
    with pytest.raises(ValidationError) as erro:
        validar_foto(gerar_imagem("gif_disfarcado.png", "GIF"))
    assert "Formato não permitido" in str(erro.value)


def test_ct051_imagem_com_lado_maior_que_4000px_e_recusada():
    with pytest.raises(ValidationError) as erro:
        validar_foto(gerar_imagem("larga.png", "PNG", (FOTO_LADO_MAXIMO + 1, 10)))
    assert "grande demais" in str(erro.value)


def test_ct051_ponteiro_do_arquivo_volta_ao_inicio_para_poder_salvar():
    arquivo = gerar_imagem()
    validar_foto(arquivo)
    assert arquivo.tell() == 0


def test_ct051_nome_do_arquivo_salvo_e_aleatorio_e_mantem_a_extensao():
    nome1 = caminho_foto_usuario(None, "Minha Foto.PNG")
    nome2 = caminho_foto_usuario(None, "Minha Foto.PNG")
    assert nome1.startswith("usuarios/") and nome1.endswith(".png")
    assert nome1 != nome2                       # nunca reaproveita o nome enviado
    assert "Minha" not in nome1


# ----------------- _validar_nome_preco (CT-019 a CT-024) -------------------- #
def conferir_preco_valido(preco_txt, esperado):
    erros, preco = _validar_nome_preco("Produto X", preco_txt)
    assert erros == []
    assert preco == esperado


def test_ct019_preco_inteiro_e_valido():
    conferir_preco_valido("10", Decimal("10.00"))


def test_ct019_preco_com_uma_casa_decimal_e_valido():
    conferir_preco_valido("12.5", Decimal("12.50"))


def test_ct019_preco_com_duas_casas_decimais_e_valido():
    conferir_preco_valido("6.70", Decimal("6.70"))


def test_ct019_menor_preco_possivel_e_valido():
    conferir_preco_valido("0.01", Decimal("0.01"))


def test_ct019_maior_preco_possivel_e_valido():
    conferir_preco_valido("99999999.99", Decimal("99999999.99"))


def test_ct019_preco_com_virgula_vem_ja_convertido_pela_view():
    """A view troca ',' por '.' antes de chamar a função (6,70 → 6.70)."""
    erros, preco = _validar_nome_preco("Produto X", "6,70".replace(",", "."))
    assert erros == [] and preco == Decimal("6.70")


def test_ct019_nome_vazio_gera_erro():
    erros, _ = _validar_nome_preco("", "10")
    assert erros == ["O nome do produto é obrigatório."]


def test_ct022_rotulo_serve_para_servico():
    erros, _ = _validar_nome_preco("", "10", rotulo="serviço")
    assert erros == ["O nome do serviço é obrigatório."]


def test_ct019_nome_com_mais_de_100_caracteres_gera_erro():
    erros, _ = _validar_nome_preco("a" * 101, "10")
    assert "O nome deve ter no máximo 100 caracteres." in erros


def conferir_preco_maior_que_zero_exigido(preco_txt):
    erros, _ = _validar_nome_preco("Produto X", preco_txt)
    assert "O preço deve ser um número maior que zero." in erros


def test_ct019_preco_zero_gera_erro():
    conferir_preco_maior_que_zero_exigido("0")


def test_ct019_preco_negativo_gera_erro():
    conferir_preco_maior_que_zero_exigido("-5")


def test_ct019_preco_nan_gera_erro():
    conferir_preco_maior_que_zero_exigido("nan")


def test_ct019_preco_infinito_gera_erro():
    conferir_preco_maior_que_zero_exigido("infinity")


def test_ct019_preco_negativo_de_um_centavo_gera_erro():
    conferir_preco_maior_que_zero_exigido("-0.01")


def conferir_preco_que_nao_e_numero(preco_txt):
    erros, preco = _validar_nome_preco("Produto X", preco_txt)
    assert erros == ["Informe um preço válido (exemplo: 12,50)."]
    assert preco is None


def test_ct019_preco_vazio_gera_erro():
    conferir_preco_que_nao_e_numero("")


def test_ct019_preco_com_letras_gera_erro():
    conferir_preco_que_nao_e_numero("abc")


def test_ct019_preco_com_virgulas_demais_gera_erro():
    conferir_preco_que_nao_e_numero("1,2,3")


def test_ct019_preco_com_simbolo_de_moeda_gera_erro():
    conferir_preco_que_nao_e_numero("R$ 10")


def test_ct019_preco_acima_do_limite_do_banco_gera_erro():
    erros, _ = _validar_nome_preco("Produto X", "100000000")
    assert "O preço informado é alto demais." in erros


def test_ct019_acumula_todos_os_erros_de_uma_vez():
    erros, _ = _validar_nome_preco("", "abc")
    assert len(erros) == 2


# ------------------- _eh_dono (CT-062: a verificação de dono) -------------------- #
# Duas classes pequenas imitam a requisição (com a sessão) e a loja: assim a função
# é testada sozinha, sem banco de dados.
class RequisicaoFalsa:
    def __init__(self, usuario_id=None):
        self.session = {} if usuario_id is None else {"usuario_id": usuario_id}


class LojaFalsa:
    def __init__(self, id_dono_id):
        self.id_dono_id = id_dono_id


def test_ct062_eh_dono_verdadeiro_quando_o_usuario_logado_e_o_dono_da_loja():
    resultado = _eh_dono(RequisicaoFalsa(7), LojaFalsa(7))
    assert resultado is True


def test_ct062_eh_dono_falso_quando_o_usuario_logado_e_outra_pessoa():
    resultado = _eh_dono(RequisicaoFalsa(8), LojaFalsa(7))
    assert resultado is False


def test_ct062_eh_dono_falso_para_visitante_sem_login():
    resultado = _eh_dono(RequisicaoFalsa(None), LojaFalsa(7))
    assert resultado is False


def test_ct062_eh_dono_falso_quando_a_loja_nao_tem_dono_cadastrado():
    resultado = _eh_dono(RequisicaoFalsa(7), LojaFalsa(None))
    assert resultado is False



# ============================================================================================ #
#  TESTES DAS VIEWS (as telas e os formulários do site)
#  Antes eram testes de integração: usavam um "navegador de mentira" (Client do Django) que passava
#  por URLs, sessão e middlewares. Agora cada teste chama a FUNÇÃO da view direto, como nos slides:
#      resultado = enviar_formulario(views.cadastro, dados)
#      assert resultado.status_code == 302
# ============================================================================================ #

# CT-005 (bloco "Cadastro de usuário")
DADOS_CADASTRO = {
    "nome": "Ana", "sobrenome": "Lima", "email": "ana@gmail.com",
    "cpf": "98765432100", "telefone": "11988887777", "senha": SENHA_VALIDA,
}


def test_ct005_cadastro_valido_cria_usuario_e_redireciona_para_login():
    sessao = nova_sessao()

    resposta = enviar_formulario(views.cadastro, DADOS_CADASTRO, sessao=sessao)

    assert resposta.status_code == 302
    assert resposta.url == reverse("login")
    usuario = Usuario.objects.get(email="ana@gmail.com")
    assert usuario.nome == "Ana"
    assert usuario.senha != SENHA_VALIDA                 # nunca guarda a senha em texto puro
    assert check_password(SENHA_VALIDA, usuario.senha)
    assert any("Cadastro realizado" in m for m in mensagens(resposta))


def conferir_cadastro_recusado(campo, valor, trecho_da_mensagem):
    dados = {**DADOS_CADASTRO, campo: valor}
    resposta = enviar_formulario(views.cadastro, dados)

    assert resposta.status_code == 200                   # volta para o formulário (não redireciona)
    assert Usuario.objects.count() == 0
    assert any(trecho_da_mensagem in m for m in mensagens(resposta))


def test_ct005_cadastro_com_email_de_dominio_fora_da_lista_nao_cria_usuario():
    conferir_cadastro_recusado("email", "ana@exemplo.com", "serviço de email")


def test_ct005_cadastro_sem_email_nao_cria_usuario():
    conferir_cadastro_recusado("email", "", "serviço de email")


def test_ct005_cadastro_com_senha_curta_nao_cria_usuario():
    conferir_cadastro_recusado("senha", "curta1A", "mínimo 8 caracteres")


def test_ct005_cadastro_com_senha_sem_numero_nao_cria_usuario():
    conferir_cadastro_recusado("senha", "semnumeroAAA", "mínimo 8 caracteres")


def test_ct005_cadastro_com_senha_sem_minuscula_nao_cria_usuario():
    conferir_cadastro_recusado("senha", "SEMMINUSCULA1", "mínimo 8 caracteres")


def test_ct005_cadastro_com_senha_sem_maiuscula_nao_cria_usuario():
    conferir_cadastro_recusado("senha", "semmaiuscula1", "mínimo 8 caracteres")


def test_ct005_cadastro_com_cpf_curto_nao_cria_usuario():
    conferir_cadastro_recusado("cpf", "123", "11 números")


def conferir_provedor_de_email_aceito(dominio):
    resposta = enviar_formulario(views.cadastro, {**DADOS_CADASTRO, "email": f"ana@{dominio}"})

    assert resposta.status_code == 302 and resposta.url == reverse("login")
    assert Usuario.objects.filter(email=f"ana@{dominio}").exists()


def test_ct005_cadastro_aceita_email_gmail():
    conferir_provedor_de_email_aceito("gmail.com")


def test_ct005_cadastro_aceita_email_hotmail():
    conferir_provedor_de_email_aceito("hotmail.com")


def test_ct005_cadastro_aceita_email_outlook():
    conferir_provedor_de_email_aceito("outlook.com")


def test_ct005_cadastro_aceita_email_yahoo():
    conferir_provedor_de_email_aceito("yahoo.com")


def test_ct005_cadastro_aceita_email_ymail():
    conferir_provedor_de_email_aceito("ymail.com")


def test_ct005_email_ou_cpf_ja_cadastrados_sao_recusados():
    usuario = criar_usuario()
    sessao = nova_sessao()

    r1 = enviar_formulario(views.cadastro, {**DADOS_CADASTRO, "email": usuario.email}, sessao=sessao)
    r2 = enviar_formulario(views.cadastro, {**DADOS_CADASTRO, "cpf": usuario.cpf}, sessao=sessao)

    assert any("e-mail já está cadastrado" in m for m in mensagens(r1))
    assert any("CPF já está cadastrado" in m for m in mensagens(r2))
    assert Usuario.objects.count() == 1


def test_ct005_tela_de_cadastro_abre_com_o_formulario():
    resposta = abrir_pagina(views.cadastro)
    assert resposta.status_code == 200
    for campo in ("nome", "sobrenome", "email", "cpf", "telefone", "senha"):
        assert f'name="{campo}"' in resposta.content.decode()


# CT-053 a CT-057 (bloco "Login")
def test_ct053_login_credenciais_validas_autentica_e_vai_para_o_perfil():
    usuario = criar_usuario()
    sessao = nova_sessao()

    resposta = enviar_formulario(views.login, {"email": usuario.email, "senha": SENHA_VALIDA}, sessao=sessao)

    assert resposta.status_code == 302
    assert resposta.url == reverse("perfil-consumidor")
    assert sessao["usuario_id"] == usuario.pk


def test_ct054_login_senha_incorreta_nao_autentica():
    usuario = criar_usuario()
    sessao = nova_sessao()

    resposta = enviar_formulario(views.login, {"email": usuario.email, "senha": "SenhaErrada1"}, sessao=sessao)

    assert resposta.status_code == 200
    assert "usuario_id" not in sessao
    assert any("inválidos" in m for m in mensagens(resposta))


def test_ct055_login_email_nao_cadastrado_nao_autentica():
    sessao = nova_sessao()

    resposta = enviar_formulario(views.login, {"email": "fantasma@gmail.com", "senha": "Qualquer1"}, sessao=sessao)

    assert resposta.status_code == 200
    assert "usuario_id" not in sessao
    assert any("inválidos" in m for m in mensagens(resposta))


def test_ct056_login_sem_email_nao_autentica():
    """No navegador o atributo `required` já barra; aqui provamos que o SERVIDOR também barra."""
    criar_usuario()
    sessao = nova_sessao()

    resposta = enviar_formulario(views.login, {"email": "", "senha": SENHA_VALIDA}, sessao=sessao)

    assert resposta.status_code == 200
    assert "usuario_id" not in sessao
    assert mensagens(resposta)  # existe mensagem de erro


def test_ct057_login_sem_senha_nao_autentica():
    usuario = criar_usuario()
    sessao = nova_sessao()

    resposta = enviar_formulario(views.login, {"email": usuario.email, "senha": ""}, sessao=sessao)

    assert resposta.status_code == 200
    assert "usuario_id" not in sessao


def test_ct053_formulario_de_login_exige_email_e_senha_no_html():
    html = abrir_pagina(views.login).content.decode()
    assert 'name="email"' in html and 'name="senha"' in html
    assert html.count("required") >= 2


# CT-017 (logout no perfil da loja) e CT-052 (logout no perfil do consumidor)
def conferir_botao_de_logout(view):
    sessao = sessao_logada(criar_usuario())

    html = abrir_pagina(view, sessao=sessao).content.decode()

    assert f'action="{reverse("logout")}"' in html
    assert "Fazer Logout" in html


def test_ct017_pagina_da_loja_logada_mostra_botao_de_logout():
    conferir_botao_de_logout(views.perfil_loja)


def test_ct052_pagina_do_consumidor_logada_mostra_botao_de_logout():
    conferir_botao_de_logout(views.perfil_consumidor)


def test_ct017_ct052_logout_encerra_a_sessao_e_bloqueia_area_restrita():
    sessao = sessao_logada(criar_usuario())

    resposta = enviar_formulario(views.logout_view, sessao=sessao)

    assert resposta.status_code == 302
    assert resposta.url == reverse("index")
    assert "usuario_id" not in sessao

    # Área restrita sem nova autenticação → manda para o login
    restrita = abrir_pagina(views.perfil_consumidor, sessao=sessao)
    assert restrita.status_code == 302
    assert restrita.url == reverse("login")


def test_ct052_logout_so_aceita_post():
    sessao = sessao_logada(criar_usuario())

    assert abrir_pagina(views.logout_view, sessao=sessao).status_code == 405
    assert sessao["usuario_id"]  # continua logado


# CT-025 a CT-030 (Recuperar senha: e-mail -> link enviado por e-mail -> nova senha)
URL = "recuperar-senha"
NOVA_SENHA = "NovaSenha456"


def trecho_do_campo(html, campo):
    """Devolve o pedaço do HTML em volta de name="campo" (onde fica o atributo required)."""
    pos = html.index(f'name="{campo}"')
    return html[pos - 80: pos + 80]


def pedir_link_de_redefinicao(sessao, usuario):
    """Passo 1 feito: pede o link e devolve o uidb64 e o token lidos do e-mail enviado."""
    enviar_formulario(views.recuperar_senha, {"email": usuario.email}, sessao=sessao)
    link = re.search(r"https?://\S+", mail.outbox[-1].body).group(0)
    _, _, uidb64, token, _ = urlparse(link).path.split("/")    # /redefinir-senha/<uidb64>/<token>/
    return {"uidb64": uidb64, "token": token}


# ------------------------------- CT-025 ------------------------------------ #
def test_ct025_pedir_o_link_envia_um_email_ao_usuario_cadastrado():
    usuario = criar_usuario()
    sessao = nova_sessao()

    resposta = enviar_formulario(views.recuperar_senha, {"email": usuario.email}, sessao=sessao)

    assert resposta.status_code == 302 and resposta.url == reverse("login")
    assert any("enviamos um link" in m for m in mensagens(resposta))
    assert len(mail.outbox) == 1
    assert mail.outbox[0].to == [usuario.email]
    assert "Redefinição de senha" in mail.outbox[0].subject
    link = re.search(r"https?://\S+", mail.outbox[0].body).group(0)
    assert resolve(urlparse(link).path).url_name == "redefinir-senha"   # o link aponta para a tela de nova senha


def test_ct025_link_do_email_abre_a_tela_de_nova_senha():
    sessao = nova_sessao()
    link = pedir_link_de_redefinicao(sessao, criar_usuario())

    resposta = abrir_pagina(views.redefinir_senha, sessao=sessao, **link)

    html = resposta.content.decode()
    assert resposta.status_code == 200
    assert 'name="nova_senha"' in html and 'name="confirmar_senha"' in html


def test_ct025_redefinir_senha_com_dados_validos_troca_a_senha():
    usuario = criar_usuario()
    sessao = nova_sessao()
    link = pedir_link_de_redefinicao(sessao, usuario)

    resposta = enviar_formulario(views.redefinir_senha, {"nova_senha": NOVA_SENHA, "confirmar_senha": NOVA_SENHA}, sessao=sessao, **link)

    assert resposta.status_code == 302 and resposta.url == reverse("login")
    assert any("Senha alterada com sucesso" in m for m in mensagens(resposta))
    usuario.refresh_from_db()
    assert check_password(NOVA_SENHA, usuario.senha)
    assert not check_password(SENHA_VALIDA, usuario.senha)

    # "A nova senha deve permitir o acesso à conta"
    login = enviar_formulario(views.login, {"email": usuario.email, "senha": NOVA_SENHA}, sessao=sessao)
    assert login.status_code == 302 and sessao["usuario_id"] == usuario.pk


def test_ct025_o_link_so_vale_uma_vez():
    usuario = criar_usuario()
    sessao = nova_sessao()
    link = pedir_link_de_redefinicao(sessao, usuario)
    enviar_formulario(views.redefinir_senha, {"nova_senha": NOVA_SENHA, "confirmar_senha": NOVA_SENHA}, sessao=sessao, **link)
    senha_depois = Usuario.objects.get(pk=usuario.pk).senha

    # a senha mudou, então o token do mesmo link deixa de valer
    segunda = enviar_formulario(views.redefinir_senha, {"nova_senha": "OutraSenha789", "confirmar_senha": "OutraSenha789"}, sessao=sessao, **link)

    assert segunda.status_code == 302 and segunda.url == reverse("recuperar-senha")
    assert any("inválido ou expirou" in m for m in mensagens(segunda))
    assert Usuario.objects.get(pk=usuario.pk).senha == senha_depois


def conferir_link_recusado(uid, token):
    usuario = criar_usuario()
    senha_antes = usuario.senha
    link = {"uidb64": uid, "token": token}

    resposta = enviar_formulario(views.redefinir_senha, {"nova_senha": NOVA_SENHA, "confirmar_senha": NOVA_SENHA}, **link)

    assert resposta.status_code == 302 and resposta.url == reverse("recuperar-senha")
    assert any("inválido ou expirou" in m for m in mensagens(resposta))
    usuario.refresh_from_db()
    assert usuario.senha == senha_antes


def test_ct025_link_com_uid_adulterado_e_recusado():
    conferir_link_recusado("uid-que-nao-e-base64-@@", "abc-123")


def test_ct025_link_de_usuario_inexistente_e_recusado():
    conferir_link_recusado(urlsafe_base64_encode(force_bytes(999999)), "abc-123")


def test_ct025_token_errado_para_usuario_existente_e_recusado():
    usuario = criar_usuario()
    uid = urlsafe_base64_encode(force_bytes(usuario.pk))
    link = {"uidb64": uid, "token": "abc-123"}

    resposta = abrir_pagina(views.redefinir_senha, **link)

    assert resposta.status_code == 302 and resposta.url == reverse("recuperar-senha")


# ------------------------------- CT-026 ------------------------------------ #
def test_ct026_email_nao_cadastrado_nao_envia_link_nem_altera_nada():
    usuario = criar_usuario()
    senha_antes = usuario.senha

    resposta = enviar_formulario(views.recuperar_senha, {"email": "naoexiste@gmail.com"})

    assert resposta.status_code == 302 and resposta.url == reverse("login")
    assert mail.outbox == []                       # nenhum e-mail com link foi enviado
    usuario.refresh_from_db()
    assert usuario.senha == senha_antes


def test_ct026_resposta_e_igual_para_email_cadastrado_e_nao_cadastrado():
    """A view responde igual nos dois casos de propósito: não revela quem tem conta no site."""
    usuario = criar_usuario()

    existente = enviar_formulario(views.recuperar_senha, {"email": usuario.email})          # uma requisição nova para cada pedido,
    inexistente = enviar_formulario(views.recuperar_senha, {"email": "naoexiste@gmail.com"})  # senão as mensagens se acumulam

    assert (existente.status_code, existente.url) == (inexistente.status_code, inexistente.url)
    assert mensagens(existente) == mensagens(inexistente)


# ------------------------------- CT-027 ------------------------------------ #
def test_ct027_senhas_diferentes_nao_alteram_a_senha():
    usuario = criar_usuario()
    senha_antes = usuario.senha
    sessao = nova_sessao()
    link = pedir_link_de_redefinicao(sessao, usuario)

    resposta = enviar_formulario(views.redefinir_senha, {"nova_senha": NOVA_SENHA, "confirmar_senha": "OutraSenha789"}, sessao=sessao, **link)

    assert resposta.status_code == 200
    assert any("não estão iguais" in m for m in mensagens(resposta))
    usuario.refresh_from_db()
    assert usuario.senha == senha_antes
    assert abrir_pagina(views.redefinir_senha, sessao=sessao, **link).status_code == 200       # o link continua valendo para tentar de novo


# ------------------------------- CT-028 ------------------------------------ #
def test_ct028_sem_email_nao_envia_link():
    usuario = criar_usuario()
    senha_antes = usuario.senha

    resposta = enviar_formulario(views.recuperar_senha, {"email": ""})

    assert resposta.status_code == 302
    assert mail.outbox == []
    usuario.refresh_from_db()
    assert usuario.senha == senha_antes


def test_ct028_html_marca_o_email_como_obrigatorio():
    html = abrir_pagina(views.recuperar_senha).content.decode()

    assert "required" in trecho_do_campo(html, "email")      # é o navegador que pede o preenchimento


# ------------------------------- CT-029 ------------------------------------ #
def test_ct029_sem_nova_senha_nao_altera_a_senha():
    usuario = criar_usuario()
    senha_antes = usuario.senha
    sessao = nova_sessao()
    link = pedir_link_de_redefinicao(sessao, usuario)

    resposta = enviar_formulario(views.redefinir_senha, {"nova_senha": "", "confirmar_senha": NOVA_SENHA}, sessao=sessao, **link)

    assert resposta.status_code == 200
    assert mensagens(resposta)
    usuario.refresh_from_db()
    assert usuario.senha == senha_antes


def test_ct029_ct030_html_marca_os_dois_campos_de_senha_como_obrigatorios():
    sessao = nova_sessao()
    link = pedir_link_de_redefinicao(sessao, criar_usuario())

    html = abrir_pagina(views.redefinir_senha, sessao=sessao, **link).content.decode()

    for campo in ("nova_senha", "confirmar_senha"):
        assert "required" in trecho_do_campo(html, campo)


def test_extra_redefinir_senha_nao_aceita_senha_vazia():
    usuario = criar_usuario()
    senha_antes = usuario.senha
    sessao = nova_sessao()
    link = pedir_link_de_redefinicao(sessao, usuario)

    resposta = enviar_formulario(views.redefinir_senha, {"nova_senha": "", "confirmar_senha": ""}, sessao=sessao, **link)

    assert resposta.status_code == 200
    assert any("A senha precisa conter" in m for m in mensagens(resposta))
    usuario.refresh_from_db()
    assert usuario.senha == senha_antes


def conferir_nova_senha_recusada(senha):
    usuario = criar_usuario()
    senha_antes = usuario.senha
    sessao = nova_sessao()
    link = pedir_link_de_redefinicao(sessao, usuario)

    resposta = enviar_formulario(views.redefinir_senha, {"nova_senha": senha, "confirmar_senha": senha}, sessao=sessao, **link)

    assert resposta.status_code == 200
    assert any("A senha precisa conter" in m for m in mensagens(resposta))
    usuario.refresh_from_db()
    assert usuario.senha == senha_antes


def test_extra_nova_senha_curta_e_recusada():
    conferir_nova_senha_recusada("Abc123")


def test_extra_nova_senha_sem_maiuscula_e_recusada():
    conferir_nova_senha_recusada("senha1234")


def test_extra_nova_senha_sem_minuscula_e_recusada():
    conferir_nova_senha_recusada("SENHA1234")


def test_extra_nova_senha_sem_numero_e_recusada():
    conferir_nova_senha_recusada("SenhaForte")


# ------------------------------- CT-030 ------------------------------------ #
def test_ct030_sem_confirmar_a_nova_senha_nao_altera_a_senha():
    usuario = criar_usuario()
    senha_antes = usuario.senha
    sessao = nova_sessao()
    link = pedir_link_de_redefinicao(sessao, usuario)

    resposta = enviar_formulario(views.redefinir_senha, {"nova_senha": NOVA_SENHA, "confirmar_senha": ""}, sessao=sessao, **link)

    assert resposta.status_code == 200
    assert mensagens(resposta)
    usuario.refresh_from_db()
    assert usuario.senha == senha_antes


# CT-038 a CT-044 (comentários e notas)
def url_da_pagina_da_loja(loja):
    return f"http://testserver{reverse('InformacoesLoja', args=[loja.id_loja])}"


def avaliar_loja(sessao, loja, nota, comentario, referer=None):
    extra = {"HTTP_REFERER": referer} if referer else {}
    dados = {"comentario": comentario}
    if nota is not None:
        dados["nota"] = nota
    return enviar_formulario(views.avaliacao_criar, dados, sessao=sessao, extras=extra, id_alvo=loja.id_loja, tipo="loja")


# ------------------------------- CT-038 ------------------------------------ #
def test_ct038_publicar_comentario_com_nota_valida():
    usuario = criar_usuario()
    loja = criar_loja(usuario)
    sessao = sessao_logada(usuario)
    pagina_da_loja = url_da_pagina_da_loja(loja)

    resposta = avaliar_loja(sessao, loja, 5, "Ótimo atendimento e produtos de qualidade.", pagina_da_loja)

    assert resposta.status_code == 302 and resposta.url == pagina_da_loja
    assert any("Avaliação salva" in m for m in mensagens(resposta))
    av = Avaliacao.objects.get()
    assert (av.nota, av.comentario) == (5, "Ótimo atendimento e produtos de qualidade.")
    assert av.id_usuario == usuario and av.id_loja == loja
    assert av.id_produto is None and av.id_servico is None


def conferir_nota_aceita(nota):
    usuario = criar_usuario()
    loja = criar_loja(usuario)

    avaliar_loja(sessao_logada(usuario), loja, nota, "ok")

    assert Avaliacao.objects.get().nota == nota


def test_ct038_aceita_a_nota_1():
    conferir_nota_aceita(1)


def test_ct038_aceita_a_nota_2():
    conferir_nota_aceita(2)


def test_ct038_aceita_a_nota_3():
    conferir_nota_aceita(3)


def test_ct038_aceita_a_nota_4():
    conferir_nota_aceita(4)


def test_ct038_aceita_a_nota_5():
    conferir_nota_aceita(5)


def test_ct038_comentario_exige_login():
    loja = criar_loja(criar_usuario())

    resposta = avaliar_loja(nova_sessao(), loja, 5, "ok")

    assert resposta.url == reverse("login")
    assert not Avaliacao.objects.exists()


def test_ct038_comentario_acima_de_1000_caracteres_e_recusado():
    usuario = criar_usuario()
    loja = criar_loja(usuario)

    resposta = avaliar_loja(sessao_logada(usuario), loja, 5, "a" * 1001)

    assert not Avaliacao.objects.exists()
    assert any("no máximo 1000" in m for m in mensagens(resposta))


# ------------------------------- CT-039 ------------------------------------ #
def conferir_comentario_sem_nota_valida(nota):
    usuario = criar_usuario()
    loja = criar_loja(usuario)

    resposta = avaliar_loja(sessao_logada(usuario), loja, nota, "Comentário sem estrelas")

    assert not Avaliacao.objects.exists()
    assert any("nota deve ser um número de 1 a 5" in m for m in mensagens(resposta))


def test_ct039_sem_o_campo_nota_o_comentario_nao_e_enviado():
    conferir_comentario_sem_nota_valida(None)


def test_ct039_nota_vazia_nao_e_enviada():
    conferir_comentario_sem_nota_valida("")


def test_ct039_nota_zero_nao_e_enviada():
    conferir_comentario_sem_nota_valida("0")


def test_ct039_nota_seis_nao_e_enviada():
    conferir_comentario_sem_nota_valida("6")


def test_ct039_nota_negativa_nao_e_enviada():
    conferir_comentario_sem_nota_valida("-1")


def test_ct039_nota_com_letras_nao_e_enviada():
    conferir_comentario_sem_nota_valida("abc")


# ------------------------------- CT-040 ------------------------------------ #
def test_ct040_comentario_aparece_na_tela_da_loja_e_continua_apos_atualizar():
    usuario = criar_usuario()
    loja = criar_loja(usuario)
    sessao = sessao_logada(usuario)
    avaliar_loja(sessao, loja, 4, "Boa experiência de compra.", url_da_pagina_da_loja(loja))

    primeira = abrir_pagina(views.InformacoesLoja, sessao=sessao, id_loja=loja.id_loja)
    atualizada = abrir_pagina(views.InformacoesLoja, sessao=sessao, id_loja=loja.id_loja)        # "atualizar a página" = nova requisição

    for pagina in (primeira, atualizada):
        assert "Boa experiência de compra." in pagina.content.decode()
        assert [(a.nota, a.comentario) for a in pagina.context["avaliacoes"]] == [(4, "Boa experiência de compra.")]


# ------------------------------- CT-041 ------------------------------------ #
def test_ct041_mesmo_usuario_nao_consegue_ter_dois_comentarios_na_mesma_loja():
    usuario = criar_usuario()
    loja = criar_loja(usuario)
    sessao = sessao_logada(usuario)

    avaliar_loja(sessao, loja, 5, "Primeiro comentário")
    avaliar_loja(sessao, loja, 3, "Segundo comentário, diferente")

    assert Avaliacao.objects.filter(id_usuario=usuario, id_loja=loja).count() == 1


def test_ct041_observacao_segundo_envio_substitui_o_texto_do_primeiro():
    """
    ATENÇÃO (comportamento real do sistema): em vez de BLOQUEAR o 2º envio, a view o trata como
    edição (update_or_create). O limite de 1 por usuário é garantido, mas o comentário antigo
    é sobrescrito e não "preservado" como o CT-041 descreve. Se o TCC exigir preservar o antigo,
    é preciso mudar a view; se aceitar "só existe 1", ajuste o texto do CT-041.
    """
    usuario = criar_usuario()
    loja = criar_loja(usuario)
    sessao = sessao_logada(usuario)

    avaliar_loja(sessao, loja, 5, "Primeiro comentário")
    avaliar_loja(sessao, loja, 3, "Segundo comentário, diferente")

    av = Avaliacao.objects.get()
    assert (av.nota, av.comentario) == (3, "Segundo comentário, diferente")


# ------------------------------- CT-042 ------------------------------------ #
def test_ct042_editar_comentario_atualiza_o_existente_sem_criar_outro():
    usuario = criar_usuario()
    loja = criar_loja(usuario)
    sessao = sessao_logada(usuario)
    avaliar_loja(sessao, loja, 3, "Atendimento razoável")
    original = Avaliacao.objects.get()

    avaliar_loja(sessao, loja, 5, "Minha experiência foi excelente.")

    assert Avaliacao.objects.count() == 1
    editado = Avaliacao.objects.get()
    assert editado.pk == original.pk                         # mesmo registro
    assert (editado.nota, editado.comentario) == (5, "Minha experiência foi excelente.")


def test_ct042_tela_mostra_botao_de_editar_so_para_o_dono_do_comentario():
    usuario = criar_usuario()
    outro_usuario = criar_outro_usuario()
    loja = criar_loja(usuario)
    Avaliacao.objects.create(nota=4, comentario="meu", id_usuario=usuario, id_loja=loja)
    Avaliacao.objects.create(nota=2, comentario="do outro", id_usuario=outro_usuario, id_loja=loja)

    html = abrir_pagina(views.InformacoesLoja, sessao=sessao_logada(usuario), id_loja=loja.id_loja).content.decode()

    assert html.count('class="info-comentario-editar"') == 1


# ------------------------------- CT-043 ------------------------------------ #
def test_ct043_visitante_ve_comentarios_e_notas_de_outros_usuarios_na_loja():
    usuario = criar_usuario()
    outro_usuario = criar_outro_usuario()
    loja = criar_loja(usuario)
    Avaliacao.objects.create(nota=5, comentario="Adorei!", id_usuario=usuario, id_loja=loja)
    Avaliacao.objects.create(nota=2, comentario="Demorou muito.", id_usuario=outro_usuario, id_loja=loja)

    resposta = abrir_pagina(views.InformacoesLoja, id_loja=loja.id_loja)   # sem login
    html = resposta.content.decode()

    assert resposta.status_code == 200
    assert "Adorei!" in html and "Demorou muito." in html
    assert "Maria" in html and "João" in html
    assert sorted(a.nota for a in resposta.context["avaliacoes"]) == [2, 5]


def test_ct043_loja_sem_comentarios_mostra_aviso():
    loja = criar_loja(criar_usuario())

    html = abrir_pagina(views.InformacoesLoja, id_loja=loja.id_loja).content.decode()

    assert "Nenhum comentário cadastrado" in html


def test_ct043_nota_sem_texto_aparece_com_o_texto_padrao():
    usuario = criar_usuario()
    loja = criar_loja(usuario)
    sessao = sessao_logada(usuario)
    avaliar_loja(sessao, loja, 5, "")

    avaliacoes = abrir_pagina(views.InformacoesLoja, sessao=sessao, id_loja=loja.id_loja).context["avaliacoes"]

    assert [(a.nota, a.comentario) for a in avaliacoes] == [(5, "(Sem comentário)")]


def test_ct043_comentarios_de_produto_aparecem_na_tela_do_produto():
    usuario = criar_usuario()
    produto = criar_produto(criar_loja(usuario))
    Avaliacao.objects.create(nota=5, comentario="Muito bom mesmo", id_usuario=usuario, id_produto=produto)

    html = abrir_pagina(views.InformacoesProduto, id_loja=produto.id_loja_id).content.decode()

    assert "Muito bom mesmo" in html


def test_ct043_comentarios_de_servico_aparecem_na_tela_do_servico():
    usuario = criar_usuario()
    servico = criar_servico(criar_loja(usuario))
    Avaliacao.objects.create(nota=4, comentario="Serviço muito rápido", id_usuario=usuario, id_servico=servico)

    html = abrir_pagina(views.InformacoesServico, id_loja=servico.id_loja_id).content.decode()

    assert "Serviço muito rápido" in html


# ------------------------------- CT-044 ------------------------------------ #
def conferir_um_comentario_por_usuario(tipo, alvo, usuario, campo):
    sessao = sessao_logada(usuario)

    enviar_formulario(views.avaliacao_criar, {"nota": 5, "comentario": "primeiro"}, sessao=sessao, tipo=tipo, id_alvo=alvo.pk)
    enviar_formulario(views.avaliacao_criar, {"nota": 1, "comentario": "segundo"}, sessao=sessao, tipo=tipo, id_alvo=alvo.pk)

    assert Avaliacao.objects.filter(id_usuario=usuario, **{campo: alvo}).count() == 1


def test_ct044_um_unico_comentario_por_usuario_na_loja():
    usuario = criar_usuario()
    loja = criar_loja(usuario)
    conferir_um_comentario_por_usuario("loja", loja, usuario, "id_loja")


def test_ct044_um_unico_comentario_por_usuario_no_produto():
    usuario = criar_usuario()
    produto = criar_produto(criar_loja(usuario))
    conferir_um_comentario_por_usuario("produto", produto, usuario, "id_produto")


def test_ct044_um_unico_comentario_por_usuario_no_servico():
    usuario = criar_usuario()
    servico = criar_servico(criar_loja(usuario))
    conferir_um_comentario_por_usuario("servico", servico, usuario, "id_servico")


def test_ct044_usuarios_diferentes_podem_comentar_o_mesmo_item():
    usuario = criar_usuario()
    outro_usuario = criar_outro_usuario()
    loja = criar_loja(usuario)
    sessao = nova_sessao()

    for u in (usuario, outro_usuario):
        sessao["usuario_id"] = u.pk                     # troca quem está "logado" na mesma sessão
        avaliar_loja(sessao, loja, 5, f"comentário de {u.nome}")

    assert Avaliacao.objects.filter(id_loja=loja).count() == 2


# CT-031 a CT-037 (pesquisa)
def buscar(sessao, termo):
    return abrir_pagina(views.buscar, {"q": termo}, sessao=sessao)


# ------------------------------- CT-031 ------------------------------------ #
def test_ct031_pesquisar_loja_pelo_nome():
    loja = criar_loja(criar_usuario())

    resposta = buscar(nova_sessao(), "Padaria Central")

    assert resposta.status_code == 200
    assert resposta.context["_template"] == "AppStoreLink/buscar.html"
    assert list(resposta.context["lojas"]) == [loja]
    assert "Padaria Central" in resposta.content.decode()


def test_ct031_pesquisa_ignora_maiusculas_e_aceita_parte_do_nome():
    loja = criar_loja(criar_usuario())

    resposta = buscar(nova_sessao(), "padaria")   # "padaria" ≠ "Padaria Central" em maiúsculas/tamanho

    assert list(resposta.context["lojas"]) == [loja]


def test_ct031_formulario_da_tela_inicial_envia_para_buscar():
    html = abrir_pagina(views.index).content.decode()
    assert f'action="{reverse("buscar")}"' in html and 'method="GET"' in html and 'name="q"' in html


# ------------------------------- CT-032 ------------------------------------ #
def test_ct032_pesquisar_produto():
    produto = criar_produto(criar_loja(criar_usuario()))

    resposta = buscar(nova_sessao(), "Pão Francês")

    assert list(resposta.context["produtos"]) == [produto]
    assert "Pão Francês" in resposta.content.decode()


# ------------------------------- CT-033 ------------------------------------ #
def test_ct033_pesquisar_servico():
    servico = criar_servico(criar_loja(criar_usuario()))

    resposta = buscar(nova_sessao(), "Entrega Express")

    assert list(resposta.context["servicos"]) == [servico]
    assert "Entrega Express" in resposta.content.decode()


# ------------------------------- CT-034 ------------------------------------ #
def test_ct034_termo_sem_correspondencia_mostra_nenhum_resultado():
    loja = criar_loja(criar_usuario())
    criar_produto(loja)
    criar_servico(loja)

    resposta = buscar(nova_sessao(), "zzzxxyyqq")

    assert resposta.status_code == 200
    assert resposta.context["total_resultados"] == 0
    assert not resposta.context["lojas"] and not resposta.context["produtos"] and not resposta.context["servicos"]
    html = resposta.content.decode()
    assert "Nenhum resultado encontrado" in html
    assert "Padaria Central" not in html and "Pão Francês" not in html


def test_ct034_pesquisa_vazia_nao_lista_nada():
    criar_loja(criar_usuario())
    assert buscar(nova_sessao(), "").context["total_resultados"] == 0


def test_ct034_pesquisa_so_com_espacos_nao_lista_nada():
    criar_loja(criar_usuario())
    assert buscar(nova_sessao(), "   ").context["total_resultados"] == 0


def test_ct034_nao_traz_registros_que_nao_correspondem():
    loja = criar_loja(criar_usuario())
    criar_produto(loja)
    criar_servico(loja)

    resposta = buscar(nova_sessao(), "Pão")

    assert [p.nome_produto for p in resposta.context["produtos"]] == ["Pão Francês"]
    assert not resposta.context["servicos"]


# ------------------------- CT-035 / CT-036 / CT-037 ------------------------- #
def test_ct035_resultado_de_loja_aponta_para_a_tela_da_loja():
    loja = criar_loja(criar_usuario())
    sessao = nova_sessao()

    html = buscar(sessao, "Padaria").content.decode()

    alvo = reverse("InformacoesLoja", args=[loja.id_loja])
    assert f'data-url="{alvo}"' in html
    pagina = abrir_pagina(views.InformacoesLoja, id_loja=loja.id_loja)
    assert pagina.status_code == 200 and "Padaria Central" in pagina.content.decode()


def test_ct036_resultado_de_produto_aponta_para_a_tela_de_produtos_da_loja():
    produto = criar_produto(criar_loja(criar_usuario()))
    sessao = nova_sessao()

    html = buscar(sessao, "Pão Francês").content.decode()

    alvo = reverse("InformacoesProduto", args=[produto.id_loja_id])
    assert f'data-url="{alvo}"' in html
    pagina = abrir_pagina(views.InformacoesProduto, id_loja=produto.id_loja_id)
    assert pagina.status_code == 200 and "Pão Francês" in pagina.content.decode()


def test_ct037_resultado_de_servico_aponta_para_a_tela_de_servicos_da_loja():
    servico = criar_servico(criar_loja(criar_usuario()))
    sessao = nova_sessao()

    html = buscar(sessao, "Entrega Express").content.decode()

    alvo = reverse("InformacoesServico", args=[servico.id_loja_id])
    assert f'data-url="{alvo}"' in html
    pagina = abrir_pagina(views.InformacoesServico, id_loja=servico.id_loja_id)
    assert pagina.status_code == 200 and "Entrega Express" in pagina.content.decode()


# ------------------------------- CT-009 ------------------------------------ #
def test_ct009_salvar_nome_e_sobrenome():
    usuario = criar_usuario()
    sessao = sessao_logada(usuario)

    resposta = enviar_formulario(views.editar_consumidor, {"nome": "Mariana", "sobrenome": "Oliveira"}, sessao=sessao)

    assert resposta.status_code == 302 and resposta.url == reverse("perfil-consumidor")
    assert any("atualizado com sucesso" in m for m in mensagens(resposta))
    usuario.refresh_from_db()
    assert (usuario.nome, usuario.sobrenome) == ("Mariana", "Oliveira")

    html = abrir_pagina(views.perfil_consumidor, sessao=sessao).content.decode()
    assert 'value="Mariana"' in html and 'value="Oliveira"' in html


def test_ct009_sobrenome_e_opcional():
    usuario = criar_usuario()

    enviar_formulario(views.editar_consumidor, {"nome": "Mariana", "sobrenome": "  "}, sessao=sessao_logada(usuario))

    usuario.refresh_from_db()
    assert usuario.nome == "Mariana" and usuario.sobrenome is None


def test_ct009_nome_vazio_nao_e_salvo():
    usuario = criar_usuario()

    resposta = enviar_formulario(views.editar_consumidor, {"nome": "   ", "sobrenome": "X"}, sessao=sessao_logada(usuario))

    assert any("precisa ter um nome" in m for m in mensagens(resposta))
    usuario.refresh_from_db()
    assert usuario.nome == "Maria"


def test_ct009_sem_login_nao_altera_ninguem():
    usuario = criar_usuario()

    with pytest.raises(Http404):
        enviar_formulario(views.editar_consumidor, {"nome": "Hacker", "sobrenome": "X"})

    usuario.refresh_from_db()
    assert usuario.nome == "Maria"


# ------------------------------- CT-047 ------------------------------------ #
def test_ct047_perfil_mostra_as_informacoes_do_usuario_autenticado():
    usuario = criar_usuario()
    criar_outro_usuario()

    resposta = abrir_pagina(views.perfil_consumidor, sessao=sessao_logada(usuario))
    html = resposta.content.decode()

    assert resposta.status_code == 200
    assert resposta.context["chave_perf_consm"] == usuario
    assert 'value="Maria"' in html and 'value="Silva"' in html
    assert "João" not in html                      # não vaza dados de outro usuário


def test_ct047_perfil_sem_login_redireciona_para_o_login():
    resposta = abrir_pagina(views.perfil_consumidor)

    assert resposta.status_code == 302 and resposta.url == reverse("login")
    assert any("precisa fazer login" in m for m in mensagens(resposta))


# ------------------------------- CT-048 ------------------------------------ #
def test_ct048_favoritar_loja_registra_e_mostra_no_perfil():
    usuario = criar_usuario()
    loja = criar_loja(usuario)
    sessao = sessao_logada(usuario)

    resposta = enviar_formulario(views.favoritar_loja, sessao=sessao, id_loja=loja.id_loja)

    assert resposta.status_code == 302 and resposta.url == reverse("perfil-consumidor")
    assert LojaFavoritas.objects.filter(id_usuario=usuario, id_loja=loja).exists()

    perfil = abrir_pagina(views.perfil_consumidor, sessao=sessao)
    assert [f.id_loja for f in perfil.context["loja_fav"]] == [loja]
    assert "Padaria Central" in perfil.content.decode()


def test_ct048_favoritar_volta_para_a_pagina_de_origem():
    usuario = criar_usuario()
    loja = criar_loja(usuario)
    origem = f"http://testserver/loja/{loja.id_loja}/"

    resposta = enviar_formulario(views.favoritar_loja, sessao=sessao_logada(usuario), extras={"HTTP_REFERER": origem}, id_loja=loja.id_loja)

    assert resposta.url == origem


def test_ct048_favoritar_de_novo_remove_dos_favoritos():
    usuario = criar_usuario()
    loja = criar_loja(usuario)
    sessao = sessao_logada(usuario)

    enviar_formulario(views.favoritar_loja, sessao=sessao, id_loja=loja.id_loja)
    enviar_formulario(views.favoritar_loja, sessao=sessao, id_loja=loja.id_loja)

    assert not LojaFavoritas.objects.filter(id_usuario=usuario, id_loja=loja).exists()


def test_ct048_favoritar_exige_login():
    loja = criar_loja(criar_usuario())

    resposta = enviar_formulario(views.favoritar_loja, id_loja=loja.id_loja)

    assert resposta.url == reverse("login")
    assert not LojaFavoritas.objects.exists()


# ------------------------------- CT-049 ------------------------------------ #
def test_ct049_perfil_lista_apenas_as_lojas_favoritadas_pelo_usuario():
    usuario = criar_usuario()
    outro_usuario = criar_outro_usuario()
    loja = criar_loja(usuario)
    categorias = criar_categorias()
    outra = Loja.objects.create(
        nome_loja="Loja Alheia", email_loja="alheia@gmail.com", telefone_loja="11900000000", cnpj="00000000000100",
        id_endereco=Endereco.objects.create(rua="R", numero_estabelecimento="1", cep="01001000"),
        id_categoria=categorias["Moda"],
    )
    LojaFavoritas.objects.create(id_usuario=usuario, id_loja=loja)
    LojaFavoritas.objects.create(id_usuario=outro_usuario, id_loja=outra)

    perfil = abrir_pagina(views.perfil_consumidor, sessao=sessao_logada(usuario))
    html = perfil.content.decode()

    assert [f.id_loja for f in perfil.context["loja_fav"]] == [loja]
    assert "Padaria Central" in html and "Loja Alheia" not in html


def test_ct049_sem_favoritas_mostra_mensagem_de_lista_vazia():
    resposta = abrir_pagina(views.perfil_consumidor, sessao=sessao_logada(criar_usuario()))

    assert list(resposta.context["loja_fav"]) == []                 # nenhuma loja favorita na lista
    assert "favorito-card" not in resposta.content.decode()         # e nenhum cartão de loja favorita aparece na tela


# ------------------------------- CT-051 ------------------------------------ #
def test_ct051_model_aceita_foto_valida_e_guarda_com_nome_aleatorio():
    """A regra de foto já está ligada ao campo Usuario.foto (model + armazenamento de arquivos)."""
    usuario = criar_usuario()

    usuario.foto = gerar_imagem("minha foto.png")
    usuario.full_clean()          # roda os validators do campo
    usuario.save()

    assert usuario.foto.name.startswith("usuarios/") and usuario.foto.name.endswith(".png")
    assert "minha" not in usuario.foto.name
    assert usuario.foto.storage.exists(usuario.foto.name)


def test_ct051_model_recusa_arquivo_que_nao_e_imagem():
    usuario = criar_usuario()
    usuario.foto = SimpleUploadedFile("falsa.jpg", b"texto")

    with pytest.raises(ValidationError):
        usuario.full_clean()


def test_ct051_enviar_foto_pelo_perfil_grava_a_foto_do_usuario():
    """O formulário do perfil (id="formEditarConsumidor") envia nome + foto para a view editar_consumidor."""
    usuario = criar_usuario()

    resposta = enviar_formulario(views.editar_consumidor, {"nome": usuario.nome, "foto": gerar_imagem("perfil.png")},
                                 sessao=sessao_logada(usuario))

    usuario.refresh_from_db()
    assert resposta.url == reverse("perfil-consumidor")
    assert usuario.foto
    assert usuario.foto.name.endswith(".png")


def test_ct051_arquivo_que_nao_e_imagem_nao_vira_foto_de_perfil():
    usuario = criar_usuario()
    texto_como_foto = SimpleUploadedFile("perfil.jpg", b"isto nao e uma imagem", content_type="image/jpeg")

    enviar_formulario(views.editar_consumidor, {"nome": usuario.nome, "foto": texto_como_foto},
                      sessao=sessao_logada(usuario))

    usuario.refresh_from_db()
    assert not usuario.foto


# CT-007, CT-008, CT-010 a CT-013, CT-016 e CT-018 (loja)
DADOS_LOJA = {
    "nome_loja": "Mercado Bom Preço",
    "rua": "Praça da Sé",
    "numero": "50",
    "cep": "01001-000",
    "email_loja": "mercado@gmail.com",
    "telefone_loja": "11955554444",
    "cnpj": "11222333000144",
    "link_loja": "https://mercado.example.com",
    "categoria": "Alimentos",
}


# ------------------------------- CT-007 ------------------------------------ #
def test_ct007_cadastrar_loja_salva_loja_e_endereco():
    usuario = criar_usuario()
    criar_categorias()

    resposta = enviar_formulario(views.perfil_loja, DADOS_LOJA, sessao=sessao_logada(usuario))

    assert resposta.status_code == 302 and resposta.url == reverse("perfil-loja")
    assert any("cadastrada com sucesso" in m for m in mensagens(resposta))

    loja = Loja.objects.get(cnpj="11222333000144")
    assert loja.nome_loja == "Mercado Bom Preço"
    assert loja.email_loja == "mercado@gmail.com"
    assert loja.telefone_loja == "11955554444"
    assert loja.id_categoria.tipo_categoria == "Alimentos"
    assert loja.id_endereco.rua == "Praça da Sé"
    assert loja.id_endereco.numero_estabelecimento == "50"
    assert loja.id_endereco.cep == "01001000"      # gravado só com os 8 dígitos


def test_ct007_informacoes_cadastradas_aparecem_no_perfil():
    usuario = criar_usuario()
    criar_categorias()
    sessao = sessao_logada(usuario)
    enviar_formulario(views.perfil_loja, DADOS_LOJA, sessao=sessao)

    html = abrir_pagina(views.perfil_loja, sessao=sessao).content.decode()

    for texto in ("Mercado Bom Preço", "mercado@gmail.com", "11955554444", "11222333000144", "Praça da Sé"):
        assert texto in html


def conferir_loja_com_dado_invalido_nao_e_criada(campo, valor, trecho):
    usuario = criar_usuario()
    criar_categorias()

    resposta = enviar_formulario(views.perfil_loja, {**DADOS_LOJA, campo: valor}, sessao=sessao_logada(usuario))

    assert resposta.status_code == 200
    assert Loja.objects.count() == 0 and Endereco.objects.count() == 0
    assert any(trecho in m for m in mensagens(resposta))


def test_ct007_email_de_dominio_fora_da_lista_nao_cria_loja():
    conferir_loja_com_dado_invalido_nao_e_criada("email_loja", "mercado@exemplo.com", "serviço de email")


def test_ct007_cnpj_curto_nao_cria_loja():
    conferir_loja_com_dado_invalido_nao_e_criada("cnpj", "123", "14 números")


def test_ct007_telefone_curto_nao_cria_loja():
    conferir_loja_com_dado_invalido_nao_e_criada("telefone_loja", "123", "11 números")


def test_ct007_categoria_inexistente_nao_cria_loja():
    conferir_loja_com_dado_invalido_nao_e_criada("categoria", "Inexistente", "categoria válida")


def test_ct007_email_cnpj_e_telefone_repetidos_sao_recusados():
    usuario = criar_usuario()
    loja = criar_loja(usuario)
    sessao = sessao_logada(usuario)

    for campo, valor in [("email_loja", loja.email_loja), ("cnpj", loja.cnpj), ("telefone_loja", loja.telefone_loja)]:
        resposta = enviar_formulario(views.perfil_loja, {**DADOS_LOJA, campo: valor}, sessao=sessao)
        assert resposta.status_code == 200
        assert any(" já " in m or " ja " in m for m in mensagens(resposta))
    assert Loja.objects.count() == 1


# ------------------------------- CT-008 ------------------------------------ #
DADOS_EDICAO = {
    "nome_loja": "Padaria Nova Era", "rua": "Praça da Sé", "numero": "200", "cep": "01001000",
    "email_loja": "novaera@gmail.com", "telefone_loja": "11933334444",
    "cnpj": "99888777000166", "link_loja": "https://novaera.example.com", "categoria": "Moda",
}


def test_ct008_editar_loja_salva_as_alteracoes_e_mostra_os_dados_novos():
    usuario = criar_usuario()
    loja = criar_loja(usuario)
    sessao = sessao_logada(usuario)

    resposta = enviar_formulario(views.loja_editar, DADOS_EDICAO, sessao=sessao, id_loja=loja.id_loja)

    assert resposta.status_code == 302
    assert resposta.url == reverse("InformacoesLoja", args=[loja.id_loja])

    loja.refresh_from_db()
    assert loja.nome_loja == "Padaria Nova Era"
    assert loja.email_loja == "novaera@gmail.com"
    assert loja.id_categoria.tipo_categoria == "Moda"
    assert loja.id_endereco.numero_estabelecimento == "200"
    assert Loja.objects.count() == 1                      # editou, não criou outra

    pagina = abrir_pagina(views.InformacoesLoja, sessao=sessao, id_loja=loja.id_loja).content.decode()
    assert "Padaria Nova Era" in pagina


def test_ct008_editar_loja_exige_login():
    loja = criar_loja(criar_usuario())

    resposta = enviar_formulario(views.loja_editar, DADOS_EDICAO, id_loja=loja.id_loja)

    assert resposta.status_code == 302 and resposta.url == reverse("login")
    loja.refresh_from_db()
    assert loja.nome_loja == "Padaria Central"           # nada mudou


def test_ct008_edicao_invalida_nao_altera_a_loja():
    usuario = criar_usuario()
    loja = criar_loja(usuario)

    enviar_formulario(views.loja_editar, {**DADOS_EDICAO, "cnpj": "123"}, sessao=sessao_logada(usuario), id_loja=loja.id_loja)

    loja.refresh_from_db()
    assert loja.nome_loja == "Padaria Central" and loja.cnpj == "12345678000199"


def test_ct008_loja_inexistente_da_404():
    sessao = sessao_logada(criar_usuario())

    with pytest.raises(Http404):
        enviar_formulario(views.loja_editar, DADOS_EDICAO, sessao=sessao, id_loja=9999)



# ------------------------------- CT-011 ------------------------------------ #
def test_ct011_cep_invalido_nao_cria_loja_e_avisa_o_usuario():
    usuario = criar_usuario()
    criar_categorias()

    resposta = enviar_formulario(views.perfil_loja, {**DADOS_LOJA, "cep": "123"}, sessao=sessao_logada(usuario))

    assert resposta.status_code == 200
    assert Loja.objects.count() == 0 and Endereco.objects.count() == 0
    assert any("CEP inválido" in m for m in mensagens(resposta))


def test_ct011_cep_nao_encontrado_nao_cria_loja_e_avisa_o_usuario():
    usuario = criar_usuario()
    criar_categorias()
    api_cep_responde(RespostaFalsa(200, {"erro": "true"}))

    resposta = enviar_formulario(views.perfil_loja, {**DADOS_LOJA, "cep": "99999999"}, sessao=sessao_logada(usuario))

    assert Loja.objects.count() == 0
    assert any("não existe" in m for m in mensagens(resposta))


def test_ct011_api_fora_do_ar_nao_cria_loja_e_avisa_o_usuario():
    usuario = criar_usuario()
    criar_categorias()
    api_cep_responde(erro=requests.ConnectionError())

    resposta = enviar_formulario(views.perfil_loja, DADOS_LOJA, sessao=sessao_logada(usuario))

    assert Loja.objects.count() == 0
    assert any("Tente novamente" in m for m in mensagens(resposta))


def conferir_endpoint_api_cep(cep, resposta_api, status_esperado, trecho):
    """É este endpoint JSON que a tela do perfil da loja chama para preencher o endereço."""
    if resposta_api is not None:
        api_cep_responde(resposta_api)

    resposta = abrir_pagina(views.api_cep, cep=cep)

    assert resposta.status_code == status_esperado
    if status_esperado == 200:
        assert resposta.json()["rua"] == "Praça da Sé"
    else:
        assert trecho in resposta.json()["erro"]


def test_ct010_endpoint_api_cep_cep_valido_responde_200():
    resposta_api = RespostaFalsa(200, {"logradouro": "Praça da Sé", "localidade": "São Paulo", "uf": "SP"})
    conferir_endpoint_api_cep("01001000", resposta_api, 200, None)


def test_ct011_endpoint_api_cep_cep_mal_formado_responde_400():
    conferir_endpoint_api_cep("123", None, 400, "CEP inválido")


def test_ct011_endpoint_api_cep_cep_inexistente_responde_404():
    conferir_endpoint_api_cep("99999999", RespostaFalsa(200, {"erro": "true"}), 404, "não existe")


def test_ct011_endpoint_api_cep_api_com_erro_responde_503():
    conferir_endpoint_api_cep("01001000", RespostaFalsa(500, {}), 503, "Tente novamente")


def test_ct010_endpoint_api_cep_so_aceita_get():
    assert enviar_formulario(views.api_cep, cep="01001000").status_code == 405


# ------------------------------- CT-012 ------------------------------------ #
def conferir_categoria_escolhida_e_salva(categoria):
    usuario = criar_usuario()
    criar_categorias()

    enviar_formulario(views.perfil_loja, {**DADOS_LOJA, "categoria": categoria}, sessao=sessao_logada(usuario))

    assert Loja.objects.get().id_categoria.tipo_categoria == categoria


def test_ct012_categoria_alimentos_pode_ser_escolhida_e_e_salva():
    conferir_categoria_escolhida_e_salva("Alimentos")


def test_ct012_categoria_moda_pode_ser_escolhida_e_e_salva():
    conferir_categoria_escolhida_e_salva("Moda")


def test_ct012_categoria_esportes_pode_ser_escolhida_e_e_salva():
    conferir_categoria_escolhida_e_salva("Esportes")


def test_ct012_categoria_construcao_pode_ser_escolhida_e_e_salva():
    conferir_categoria_escolhida_e_salva("Construção")


def test_ct012_categoria_saude_pode_ser_escolhida_e_e_salva():
    conferir_categoria_escolhida_e_salva("Saúde")


def test_ct012_categoria_pets_pode_ser_escolhida_e_e_salva():
    conferir_categoria_escolhida_e_salva("Pets")


def test_ct012_categoria_ambiente_pode_ser_escolhida_e_e_salva():
    conferir_categoria_escolhida_e_salva("Ambiente")


def test_ct012_categoria_tecnologia_pode_ser_escolhida_e_e_salva():
    conferir_categoria_escolhida_e_salva("Tecnologia")


def test_ct012_categoria_beleza_pode_ser_escolhida_e_e_salva():
    conferir_categoria_escolhida_e_salva("Beleza")


def test_ct012_categoria_outros_pode_ser_escolhida_e_e_salva():
    conferir_categoria_escolhida_e_salva("Outros")


def test_ct012_categoria_escolhida_permanece_no_perfil():
    usuario = criar_usuario()
    criar_categorias()
    sessao = sessao_logada(usuario)
    enviar_formulario(views.perfil_loja, {**DADOS_LOJA, "categoria": "Pets"}, sessao=sessao)

    html = abrir_pagina(views.perfil_loja, sessao=sessao).content.decode()

    assert 'id="categoria-input"' in html and 'value="Pets"' in html


# ------------------------------- CT-013 ------------------------------------ #
def test_ct013_foto_da_loja_enviada_fica_associada_a_loja():
    usuario = criar_usuario()
    criar_categorias()

    enviar_formulario(views.perfil_loja, {**DADOS_LOJA, "foto_estabelecimento": gerar_imagem("loja.png")}, sessao=sessao_logada(usuario))

    assert Loja.objects.get().foto_estabelecimento


# ------------------------------- CT-016 ------------------------------------ #
def test_ct016_excluir_loja_apaga_loja_endereco_e_dados_ligados():
    usuario = criar_usuario()
    outro_usuario = criar_outro_usuario()
    loja = criar_loja(usuario)
    criar_produto(loja)
    criar_servico(loja)
    LojaFavoritas.objects.create(id_usuario=usuario, id_loja=loja)
    Avaliacao.objects.create(nota=5, comentario="ótima", id_usuario=outro_usuario, id_loja=loja)
    id_endereco = loja.id_endereco_id

    resposta = enviar_formulario(views.loja_excluir, sessao=sessao_logada(usuario), id_loja=loja.id_loja)

    assert resposta.status_code == 302 and resposta.url == reverse("perfil-loja")
    assert any("foi excluída" in m for m in mensagens(resposta))
    assert not Loja.objects.exists()
    assert not Endereco.objects.filter(pk=id_endereco).exists()    # endereço órfão removido
    assert not Produto.objects.exists() and not Servico.objects.exists()
    assert not LojaFavoritas.objects.exists() and not Avaliacao.objects.exists()


def test_ct016_depois_de_excluir_o_perfil_deixa_de_mostrar_a_loja():
    usuario = criar_usuario()
    loja = criar_loja(usuario)
    sessao = sessao_logada(usuario)
    enviar_formulario(views.loja_excluir, sessao=sessao, id_loja=loja.id_loja)

    resposta = abrir_pagina(views.perfil_loja, sessao=sessao)

    assert resposta.context["loja"] is None
    assert 'value="Padaria Central"' not in resposta.content.decode()   # o campo Nome não vem mais preenchido


def test_ct016_excluir_so_aceita_post():
    usuario = criar_usuario()
    loja = criar_loja(usuario)

    resposta = abrir_pagina(views.loja_excluir, sessao=sessao_logada(usuario), id_loja=loja.id_loja)

    assert resposta.status_code == 405
    assert Loja.objects.count() == 1


def test_ct016_visitante_sem_login_nao_pode_excluir_loja():
    loja = criar_loja(criar_usuario())

    enviar_formulario(views.loja_excluir, id_loja=loja.id_loja)

    assert Loja.objects.filter(pk=loja.pk).exists()


# ------------------------------- CT-018 ------------------------------------ #
def conferir_loja_com_campo_vazio_nao_e_salva(campo_vazio):
    usuario = criar_usuario()
    criar_categorias()

    resposta = enviar_formulario(views.perfil_loja, {**DADOS_LOJA, campo_vazio: ""}, sessao=sessao_logada(usuario))

    assert Loja.objects.count() == 0, f"a loja foi salva com '{campo_vazio}' vazio"
    assert mensagens(resposta)          # o usuário é avisado do problema


def test_ct018_loja_sem_cep_nao_e_salva():
    conferir_loja_com_campo_vazio_nao_e_salva("cep")


def test_ct018_loja_sem_email_nao_e_salva():
    conferir_loja_com_campo_vazio_nao_e_salva("email_loja")


def test_ct018_loja_sem_telefone_nao_e_salva():
    conferir_loja_com_campo_vazio_nao_e_salva("telefone_loja")


def test_ct018_loja_sem_cnpj_nao_e_salva():
    conferir_loja_com_campo_vazio_nao_e_salva("cnpj")


def test_ct018_loja_sem_categoria_nao_e_salva():
    conferir_loja_com_campo_vazio_nao_e_salva("categoria")


def test_ct018_loja_sem_nome_nao_e_salva():
    conferir_loja_com_campo_vazio_nao_e_salva("nome_loja")


def test_ct018_loja_sem_rua_nao_e_salva():
    conferir_loja_com_campo_vazio_nao_e_salva("rua")


def test_ct018_loja_sem_numero_nao_e_salva():
    conferir_loja_com_campo_vazio_nao_e_salva("numero")


# CT-004 (categorias), CT-006 (sua loja), CT-045 (suporte) e CT-046 (tutorial)
ROTAS_CATEGORIA = {
    "Alimentos": "CatAlimentos", "Moda": "CatModa", "Esportes": "CatEsportes",
    "Construção": "CatConstrucao", "Saúde": "CatSaude", "Pets": "CatPets",
    "Ambiente": "CatAmbiente", "Tecnologia": "CatTecnologia", "Beleza": "CatBeleza",
    "Outros": "CatOutros",
}


# ------------------------------- CT-004 ------------------------------------ #
def test_ct004_as_10_categorias_previstas_existem_no_teste():
    assert sorted(ROTAS_CATEGORIA) == sorted(CATEGORIAS) and len(CATEGORIAS) == 10


def conferir_categoria_na_barra_lateral(nome):
    rota = ROTAS_CATEGORIA[nome]
    html = abrir_pagina(views.index).content.decode()
    padrao = rf'<a[^>]*class="cat-btn [^"]*"[^>]*href="{re.escape(reverse(rota))}"[^>]*>(?:(?!</a>).)*{nome}'
    assert re.search(padrao, html, re.S), f"categoria {nome} não aparece na barra lateral"


def test_ct004_barra_lateral_exibe_alimentos_com_o_link_certo():
    conferir_categoria_na_barra_lateral("Alimentos")


def test_ct004_barra_lateral_exibe_moda_com_o_link_certo():
    conferir_categoria_na_barra_lateral("Moda")


def test_ct004_barra_lateral_exibe_esportes_com_o_link_certo():
    conferir_categoria_na_barra_lateral("Esportes")


def test_ct004_barra_lateral_exibe_construcao_com_o_link_certo():
    conferir_categoria_na_barra_lateral("Construção")


def test_ct004_barra_lateral_exibe_saude_com_o_link_certo():
    conferir_categoria_na_barra_lateral("Saúde")


def test_ct004_barra_lateral_exibe_pets_com_o_link_certo():
    conferir_categoria_na_barra_lateral("Pets")


def test_ct004_barra_lateral_exibe_ambiente_com_o_link_certo():
    conferir_categoria_na_barra_lateral("Ambiente")


def test_ct004_barra_lateral_exibe_tecnologia_com_o_link_certo():
    conferir_categoria_na_barra_lateral("Tecnologia")


def test_ct004_barra_lateral_exibe_beleza_com_o_link_certo():
    conferir_categoria_na_barra_lateral("Beleza")


def test_ct004_barra_lateral_exibe_outros_com_o_link_certo():
    conferir_categoria_na_barra_lateral("Outros")


def test_ct004_barra_lateral_tem_exatamente_10_categorias():
    html = abrir_pagina(views.index).content.decode()
    assert len(re.findall(r'class="cat-btn ', html)) == 10


def conferir_pagina_da_categoria_lista_so_lojas_dela(nome):
    """Complemento: clicar na categoria abre uma página que só mostra lojas daquela categoria."""
    criar_loja(criar_usuario())

    resposta = abrir_pagina(getattr(views, ROTAS_CATEGORIA[nome]))

    assert resposta.status_code == 200
    nomes = [l.nome_loja for l in resposta.context["lojas"]]
    assert ("Padaria Central" in nomes) == (nome == "Alimentos")


def test_ct004_pagina_da_categoria_alimentos_lista_so_lojas_dela():
    conferir_pagina_da_categoria_lista_so_lojas_dela("Alimentos")


def test_ct004_pagina_da_categoria_moda_lista_so_lojas_dela():
    conferir_pagina_da_categoria_lista_so_lojas_dela("Moda")


def test_ct004_pagina_da_categoria_esportes_lista_so_lojas_dela():
    conferir_pagina_da_categoria_lista_so_lojas_dela("Esportes")


def test_ct004_pagina_da_categoria_construcao_lista_so_lojas_dela():
    conferir_pagina_da_categoria_lista_so_lojas_dela("Construção")


def test_ct004_pagina_da_categoria_saude_lista_so_lojas_dela():
    conferir_pagina_da_categoria_lista_so_lojas_dela("Saúde")


def test_ct004_pagina_da_categoria_pets_lista_so_lojas_dela():
    conferir_pagina_da_categoria_lista_so_lojas_dela("Pets")


def test_ct004_pagina_da_categoria_ambiente_lista_so_lojas_dela():
    conferir_pagina_da_categoria_lista_so_lojas_dela("Ambiente")


def test_ct004_pagina_da_categoria_tecnologia_lista_so_lojas_dela():
    conferir_pagina_da_categoria_lista_so_lojas_dela("Tecnologia")


def test_ct004_pagina_da_categoria_beleza_lista_so_lojas_dela():
    conferir_pagina_da_categoria_lista_so_lojas_dela("Beleza")


def test_ct004_pagina_da_categoria_outros_lista_so_lojas_dela():
    conferir_pagina_da_categoria_lista_so_lojas_dela("Outros")


# ------------------------------- CT-006 ------------------------------------ #
def test_ct006_inicio_tem_botao_sua_loja_apontando_para_o_perfil_da_loja():
    html = abrir_pagina(views.index).content.decode()
    padrao = rf'href="{re.escape(reverse("perfil-loja"))}"[^>]*>(?:(?!</a>).)*Sua loja'
    assert re.search(padrao, html, re.S | re.I)


def test_ct006_usuario_autenticado_ve_a_tela_de_gerenciamento_da_loja():
    resposta = abrir_pagina(views.perfil_loja, sessao=sessao_logada(criar_usuario()))
    html = resposta.content.decode()

    assert resposta.status_code == 200
    assert 'id="formLoja"' in html          # formulário para criar/editar a loja
    assert "Salvar Loja" in html
    assert "Para criar sua loja você precisa fazer login" not in html


def test_ct006_loja_ja_cadastrada_aparece_para_ser_gerenciada():
    usuario = criar_usuario()
    loja = criar_loja(usuario)

    resposta = abrir_pagina(views.perfil_loja, sessao=sessao_logada(usuario))
    html = resposta.content.decode()

    assert resposta.context["loja"] == loja
    assert "Padaria Central" in html
    assert "Excluir loja" in html


def test_ct006_visitante_nao_autenticado_e_enviado_para_o_login():
    resposta = abrir_pagina(views.perfil_loja)

    assert resposta.status_code == 302 and resposta.url == reverse("login")
    assert any("precisa fazer login" in m for m in mensagens(resposta))


# ------------------------------- CT-045 ------------------------------------ #
def test_ct045_tela_de_suporte_exibe_o_email_oficial():
    resposta = abrir_pagina(views.suporte)
    html = resposta.content.decode()

    assert resposta.status_code == 200
    assert "StoreLinkOficialSuporte@gmail.com" in html
    assert 'href="mailto:StoreLinkOficialSuporte@gmail.com"' in html


# ------------------------------- CT-046 ------------------------------------ #
def imagens_do_tutorial():
    html = abrir_pagina(views.tutorial).content.decode()
    # o Django escreve o espaço do nome do arquivo como %20 na URL
    numeros = re.findall(r"/static/AppStoreLink/images/tutorial(?:%20| )(\d+)\.png", html)
    return [f"tutorial {n}.png" for n in numeros]


def test_ct046_tutorial_mostra_8_fotos_na_ordem_prevista():
    assert imagens_do_tutorial() == [f"tutorial {n}.png" for n in range(1, 9)]


def test_ct046_todos_os_arquivos_de_foto_do_tutorial_existem():
    ausentes = [nome for nome in imagens_do_tutorial()
                if finders.find(f"AppStoreLink/images/{nome}") is None]
    assert ausentes == []


# CT-019 a CT-024 (produtos e serviços)
REFERER_PRODUTOS = {"HTTP_REFERER": "http://testserver/produtos-loja/"}


def dados_produto(**extra):
    categorias = criar_categorias()
    return {
        "nome_produto": "Bolo de Cenoura", "preco_produto": "12,50",
        "descricao_produto": "Com cobertura de chocolate",
        "id_categoria": str(categorias["Alimentos"].id_categoria), **extra,
    }


# ------------------------------- CT-019 ------------------------------------ #
def test_ct019_adicionar_produto_salva_e_aparece_na_lista_da_loja():
    usuario = criar_usuario()
    loja = criar_loja(usuario)
    sessao = sessao_logada(usuario)

    resposta = enviar_formulario(views.produto_criar, dados_produto(), sessao=sessao)

    assert resposta.status_code == 302 and resposta.url == reverse("produtos-loja")
    assert any("cadastrado com sucesso" in m for m in mensagens(resposta))

    produto = Produto.objects.get(nome_produto="Bolo de Cenoura")
    assert produto.preco == Decimal("12.50")          # vírgula virou ponto
    assert produto.descricao == "Com cobertura de chocolate"
    assert produto.id_loja == loja

    pagina = abrir_pagina(views.produtos_loja, sessao=sessao)
    assert produto in pagina.context["produtos"]
    assert "Bolo de Cenoura" in pagina.content.decode()


def test_ct019_descricao_vazia_e_gravada_como_nula():
    usuario = criar_usuario()
    criar_loja(usuario)

    enviar_formulario(views.produto_criar, dados_produto(descricao_produto=""), sessao=sessao_logada(usuario))

    assert Produto.objects.get().descricao is None


def conferir_produto_invalido_nao_e_cadastrado(campo, valor, trecho):
    usuario = criar_usuario()
    criar_loja(usuario)

    resposta = enviar_formulario(views.produto_criar, dados_produto(**{campo: valor}), sessao=sessao_logada(usuario))

    assert resposta.status_code == 302
    assert Produto.objects.count() == 0
    assert any(trecho in m for m in mensagens(resposta))


def test_ct019_produto_sem_nome_nao_e_cadastrado():
    conferir_produto_invalido_nao_e_cadastrado("nome_produto", "", "nome do produto é obrigatório")


def test_ct019_produto_com_preco_em_letras_nao_e_cadastrado():
    conferir_produto_invalido_nao_e_cadastrado("preco_produto", "abc", "preço válido")


def test_ct019_produto_com_preco_zero_nao_e_cadastrado():
    conferir_produto_invalido_nao_e_cadastrado("preco_produto", "0", "maior que zero")


def test_ct019_produto_com_preco_negativo_nao_e_cadastrado():
    conferir_produto_invalido_nao_e_cadastrado("preco_produto", "-3", "maior que zero")


def test_ct019_produto_com_categoria_inexistente_nao_e_cadastrado():
    conferir_produto_invalido_nao_e_cadastrado("id_categoria", "9999", "categoria válida")


def test_ct019_produto_sem_categoria_nao_e_cadastrado():
    conferir_produto_invalido_nao_e_cadastrado("id_categoria", "", "categoria válida")


def test_ct019_sem_loja_cadastrada_nao_cadastra_produto():
    sessao = sessao_logada(criar_usuario())

    resposta = enviar_formulario(views.produto_criar, dados_produto(), sessao=sessao)

    assert Produto.objects.count() == 0
    assert any("Cadastre uma loja" in m for m in mensagens(resposta))


def test_ct019_visitante_sem_login_nao_pode_cadastrar_produto():
    criar_loja(criar_usuario())

    enviar_formulario(views.produto_criar, dados_produto())

    assert Produto.objects.count() == 0


# ------------------------------- CT-020 ------------------------------------ #
def test_ct020_editar_produto_salva_as_alteracoes():
    usuario = criar_usuario()
    produto = criar_produto(criar_loja(usuario))
    sessao = sessao_logada(usuario)

    resposta = enviar_formulario(views.produto_editar, {
        "nome_produto": "Pão de Queijo", "preco_produto": "3,75", "descricao_produto": "Mineiro",
    }, sessao=sessao, extras=REFERER_PRODUTOS, id_produto=produto.id_produto)

    assert resposta.status_code == 302 and resposta.url == "http://testserver/produtos-loja/"
    produto.refresh_from_db()
    assert (produto.nome_produto, produto.preco, produto.descricao) == ("Pão de Queijo", Decimal("3.75"), "Mineiro")
    assert Produto.objects.count() == 1
    assert "Pão de Queijo" in abrir_pagina(views.produtos_loja, sessao=sessao).content.decode()


def test_ct020_edicao_invalida_nao_altera_o_produto():
    usuario = criar_usuario()
    produto = criar_produto(criar_loja(usuario))

    resposta = enviar_formulario(views.produto_editar, {
        "nome_produto": "", "preco_produto": "abc", "descricao_produto": "x",
    }, sessao=sessao_logada(usuario), extras=REFERER_PRODUTOS, id_produto=produto.id_produto)

    produto.refresh_from_db()
    assert produto.nome_produto == "Pão Francês" and produto.preco == Decimal("1.50")
    assert len(mensagens(resposta)) == 2


def test_ct020_redirecionamento_ignora_site_de_fora():
    """_voltar() só aceita voltar para o próprio site (proteção contra 'open redirect')."""
    usuario = criar_usuario()
    produto = criar_produto(criar_loja(usuario))

    resposta = enviar_formulario(views.produto_editar, {"nome_produto": "X", "preco_produto": "1"}, sessao=sessao_logada(usuario), extras={"HTTP_REFERER": "http://site-malicioso.com/"}, id_produto=produto.id_produto)

    assert resposta.url == reverse("index")


# ------------------------------- CT-021 ------------------------------------ #
def test_ct021_excluir_produto_remove_da_lista():
    usuario = criar_usuario()
    produto = criar_produto(criar_loja(usuario))
    sessao = sessao_logada(usuario)

    resposta = enviar_formulario(views.produto_excluir, sessao=sessao, extras=REFERER_PRODUTOS, id_produto=produto.id_produto)

    assert resposta.status_code == 302
    assert any('"Pão Francês" foi excluído' in m for m in mensagens(resposta))
    assert not Produto.objects.filter(pk=produto.pk).exists()
    assert produto not in abrir_pagina(views.produtos_loja, sessao=sessao).context["produtos"]


def test_ct021_excluir_exige_login():
    produto = criar_produto(criar_loja(criar_usuario()))

    resposta = enviar_formulario(views.produto_excluir, id_produto=produto.id_produto)

    assert resposta.url == reverse("login")
    assert Produto.objects.filter(pk=produto.pk).exists()


def test_ct021_excluir_produto_que_nao_existe_mais_devolve_404():
    sessao = sessao_logada(criar_usuario())

    with pytest.raises(Http404):
        enviar_formulario(views.produto_excluir, sessao=sessao, extras=REFERER_PRODUTOS, id_produto=9999)



DADOS_SERVICO = {"nome_servico": "Corte de Cabelo", "preco": "45,00", "descricao": "Corte masculino"}


# ------------------------------- CT-022 ------------------------------------ #
def test_ct022_adicionar_servico_salva_e_aparece_na_lista():
    usuario = criar_usuario()
    loja = criar_loja(usuario)
    sessao = sessao_logada(usuario)

    resposta = enviar_formulario(views.servicos_loja, DADOS_SERVICO, sessao=sessao)

    assert resposta.status_code == 302 and resposta.url == reverse("servicos-loja")
    servico = Servico.objects.get(nome_servico="Corte de Cabelo")
    assert servico.preco == Decimal("45.00") and servico.id_loja == loja

    pagina = abrir_pagina(views.servicos_loja, sessao=sessao)
    assert servico in pagina.context["servicos"]
    assert "Corte de Cabelo" in pagina.content.decode()


def conferir_servico_invalido_nao_e_cadastrado(campo, valor, trecho):
    usuario = criar_usuario()
    criar_loja(usuario)

    resposta = enviar_formulario(views.servicos_loja, {**DADOS_SERVICO, campo: valor}, sessao=sessao_logada(usuario))

    assert resposta.status_code == 200                # recarrega a página mostrando os erros
    assert Servico.objects.count() == 0
    assert any(trecho in m for m in mensagens(resposta))


def test_ct022_servico_sem_nome_nao_e_cadastrado():
    conferir_servico_invalido_nao_e_cadastrado("nome_servico", "", "nome do serviço é obrigatório")


def test_ct022_servico_com_nome_de_mais_de_100_caracteres_nao_e_cadastrado():
    conferir_servico_invalido_nao_e_cadastrado("nome_servico", "a" * 101, "no máximo 100")


def test_ct022_servico_com_preco_em_letras_nao_e_cadastrado():
    conferir_servico_invalido_nao_e_cadastrado("preco", "abc", "preço válido")


def test_ct022_servico_com_preco_zero_nao_e_cadastrado():
    conferir_servico_invalido_nao_e_cadastrado("preco", "0", "maior que zero")


def test_ct022_sem_loja_cadastrada_nao_cadastra_servico():
    sessao = sessao_logada(criar_usuario())

    resposta = enviar_formulario(views.servicos_loja, DADOS_SERVICO, sessao=sessao)

    assert Servico.objects.count() == 0
    assert any("Cadastre uma loja" in m for m in mensagens(resposta))


# ------------------------------- CT-023 ------------------------------------ #
def test_ct023_editar_servico_salva_as_alteracoes():
    usuario = criar_usuario()
    servico = criar_servico(criar_loja(usuario))
    sessao = sessao_logada(usuario)

    resposta = enviar_formulario(views.servico_editar, {
        "nome_servico": "Entrega Super Rápida", "preco": "14,90", "descricao": "Em 15 minutos",
    }, sessao=sessao, id_servico=servico.id_servico)

    assert resposta.status_code == 302
    assert resposta.url == reverse("InformacoesServico", args=[servico.id_loja_id])
    servico.refresh_from_db()
    assert (servico.nome_servico, servico.preco, servico.descricao) == (
        "Entrega Super Rápida", Decimal("14.90"), "Em 15 minutos")
    assert "Entrega Super Rápida" in abrir_pagina(views.InformacoesServico, sessao=sessao, id_loja=servico.id_loja_id).content.decode()


def test_ct023_editar_servico_exige_login():
    servico = criar_servico(criar_loja(criar_usuario()))

    resposta = enviar_formulario(views.servico_editar, {"nome_servico": "X", "preco": "1"}, id_servico=servico.id_servico)

    assert resposta.url == reverse("login")
    servico.refresh_from_db()
    assert servico.nome_servico == "Entrega Express"


def test_ct023_edicao_invalida_mostra_erro_sem_quebrar():
    usuario = criar_usuario()
    servico = criar_servico(criar_loja(usuario))

    resposta = enviar_formulario(views.servico_editar, {"nome_servico": "", "preco": "abc"}, sessao=sessao_logada(usuario), id_servico=servico.id_servico)

    assert resposta.status_code == 302
    servico.refresh_from_db()
    assert servico.nome_servico == "Entrega Express"


# ------------------------------- CT-024 ------------------------------------ #
def test_ct024_excluir_servico_remove_da_lista():
    usuario = criar_usuario()
    servico = criar_servico(criar_loja(usuario))
    sessao = sessao_logada(usuario)

    resposta = enviar_formulario(views.servico_excluir, sessao=sessao, id_servico=servico.id_servico)

    assert resposta.status_code == 302
    assert resposta.url == reverse("InformacoesServico", args=[servico.id_loja_id])
    assert any('"Entrega Express" foi excluído' in m for m in mensagens(resposta))
    assert not Servico.objects.exists()
    assert servico not in abrir_pagina(views.servicos_loja, sessao=sessao).context["servicos"]


def test_ct024_excluir_servico_exige_login():
    servico = criar_servico(criar_loja(criar_usuario()))

    resposta = enviar_formulario(views.servico_excluir, id_servico=servico.id_servico)

    assert resposta.url == reverse("login")
    assert Servico.objects.exists()


def test_ct024_excluir_servico_inexistente_da_404():
    sessao = sessao_logada(criar_usuario())

    with pytest.raises(Http404):
        enviar_formulario(views.servico_excluir, sessao=sessao, id_servico=9999)


# ===================== CT-058 a CT-065 — Verificação de DONO ===================== #
# "Dono" = a Maria (usuário logado), dona da loja criada por criar_loja(usuario).
# "Alheia" = loja do João: a Maria (logada) NÃO é a dona.

# ------------------------------- CT-058 ------------------------------------ #
def test_ct058_dono_edita_a_propria_loja():
    usuario = criar_usuario()
    loja = criar_loja(usuario)
    assert loja.id_dono_id == usuario.pk          # pré-condição: é dono de verdade

    resposta = enviar_formulario(views.loja_editar, DADOS_EDICAO, sessao=sessao_logada(usuario), id_loja=loja.id_loja)

    assert resposta.status_code == 302
    assert resposta.url == reverse("InformacoesLoja", args=[loja.id_loja])
    loja.refresh_from_db()
    assert loja.nome_loja == "Padaria Nova Era"
    assert Loja.objects.count() == 1                                # editou, não criou outra


def test_ct058_dono_exclui_a_propria_loja():
    usuario = criar_usuario()
    loja = criar_loja(usuario)
    assert loja.id_dono_id == usuario.pk

    resposta = enviar_formulario(views.loja_excluir, sessao=sessao_logada(usuario), id_loja=loja.id_loja)

    assert resposta.status_code == 302 and resposta.url == reverse("perfil-loja")
    assert any("foi excluída" in m for m in mensagens(resposta))
    assert not Loja.objects.exists()


# ------------------------------- CT-059 ------------------------------------ #
def test_ct059_dono_edita_o_proprio_produto():
    usuario = criar_usuario()
    produto = criar_produto(criar_loja(usuario))
    assert produto.id_loja.id_dono_id == usuario.pk

    resposta = enviar_formulario(views.produto_editar, {
        "nome_produto": "Pão de Queijo", "preco_produto": "3,75", "descricao_produto": "Mineiro",
    }, sessao=sessao_logada(usuario), extras=REFERER_PRODUTOS, id_produto=produto.id_produto)

    assert resposta.status_code == 302
    assert any("atualizado com sucesso" in m for m in mensagens(resposta))
    produto.refresh_from_db()
    assert (produto.nome_produto, produto.preco, produto.descricao) == ("Pão de Queijo", Decimal("3.75"), "Mineiro")


def test_ct059_dono_exclui_o_proprio_produto():
    usuario = criar_usuario()
    produto = criar_produto(criar_loja(usuario))

    resposta = enviar_formulario(views.produto_excluir, sessao=sessao_logada(usuario), extras=REFERER_PRODUTOS, id_produto=produto.id_produto)

    assert resposta.status_code == 302
    assert any('"Pão Francês" foi excluído' in m for m in mensagens(resposta))
    assert not Produto.objects.filter(pk=produto.pk).exists()


# ------------------------------- CT-060 ------------------------------------ #
def test_ct060_dono_edita_o_proprio_servico():
    usuario = criar_usuario()
    servico = criar_servico(criar_loja(usuario))
    assert servico.id_loja.id_dono_id == usuario.pk

    resposta = enviar_formulario(views.servico_editar, {
        "nome_servico": "Entrega Super Rápida", "preco": "14,90", "descricao": "Em 15 minutos",
    }, sessao=sessao_logada(usuario), id_servico=servico.id_servico)

    assert resposta.status_code == 302
    assert resposta.url == reverse("InformacoesServico", args=[servico.id_loja_id])
    servico.refresh_from_db()
    assert (servico.nome_servico, servico.preco) == ("Entrega Super Rápida", Decimal("14.90"))


def test_ct060_dono_exclui_o_proprio_servico():
    usuario = criar_usuario()
    servico = criar_servico(criar_loja(usuario))

    resposta = enviar_formulario(views.servico_excluir, sessao=sessao_logada(usuario), id_servico=servico.id_servico)

    assert resposta.status_code == 302
    assert resposta.url == reverse("InformacoesServico", args=[servico.id_loja_id])
    assert any('"Entrega Express" foi excluído' in m for m in mensagens(resposta))
    assert not Servico.objects.exists()


# ------------------------------- CT-061 ------------------------------------ #
def test_ct061_dono_edita_o_proprio_comentario():
    usuario = criar_usuario()
    loja = criar_loja(usuario)
    Avaliacao.objects.create(nota=3, comentario="Atendimento razoável", id_usuario=usuario, id_loja=loja)
    original = Avaliacao.objects.get()

    avaliar_loja(sessao_logada(usuario), loja, 5, "Mudei de ideia: excelente!")

    assert Avaliacao.objects.count() == 1                           # editou, não criou outro
    editado = Avaliacao.objects.get()
    assert editado.pk == original.pk and editado.id_usuario == usuario
    assert (editado.nota, editado.comentario) == (5, "Mudei de ideia: excelente!")


def test_ct061_dono_exclui_o_proprio_comentario():
    usuario = criar_usuario()
    loja = criar_loja(usuario)
    av = Avaliacao.objects.create(nota=4, comentario="Bom", id_usuario=usuario, id_loja=loja)

    resposta = enviar_formulario(views.avaliacao_excluir, sessao=sessao_logada(usuario), id_avaliacao=av.pk)

    assert resposta.status_code == 302
    assert not Avaliacao.objects.filter(pk=av.pk).exists()


# ------------------------------- CT-062 ------------------------------------ #
def test_ct062_nao_dono_nao_consegue_editar_a_loja_e_recebe_404():
    usuario = criar_usuario()
    loja_alheia = criar_loja(criar_outro_usuario())

    with pytest.raises(Http404):
        enviar_formulario(views.loja_editar, DADOS_EDICAO, sessao=sessao_logada(usuario), id_loja=loja_alheia.id_loja)

    loja_alheia.refresh_from_db()
    assert loja_alheia.nome_loja == "Padaria Central"               # nada mudou


def test_ct062_nao_dono_nao_consegue_excluir_a_loja_e_recebe_404():
    usuario = criar_usuario()
    loja_alheia = criar_loja(criar_outro_usuario())

    with pytest.raises(Http404):
        enviar_formulario(views.loja_excluir, sessao=sessao_logada(usuario), id_loja=loja_alheia.id_loja)

    assert Loja.objects.filter(pk=loja_alheia.pk).exists()          # continua existindo


# ------------------------------- CT-063 ------------------------------------ #
def test_ct063_nao_dono_nao_consegue_editar_o_produto_e_recebe_404():
    usuario = criar_usuario()
    produto = criar_produto(criar_loja(criar_outro_usuario()))

    with pytest.raises(Http404):
        enviar_formulario(views.produto_editar, {
            "nome_produto": "Invadido", "preco_produto": "99", "descricao_produto": "x",
        }, sessao=sessao_logada(usuario), extras=REFERER_PRODUTOS, id_produto=produto.id_produto)

    produto.refresh_from_db()
    assert (produto.nome_produto, produto.preco) == ("Pão Francês", Decimal("1.50"))


def test_ct063_nao_dono_nao_consegue_excluir_o_produto_e_recebe_404():
    usuario = criar_usuario()
    produto = criar_produto(criar_loja(criar_outro_usuario()))

    with pytest.raises(Http404):
        enviar_formulario(views.produto_excluir, sessao=sessao_logada(usuario), extras=REFERER_PRODUTOS, id_produto=produto.id_produto)

    assert Produto.objects.filter(pk=produto.pk).exists()


# ------------------------------- CT-064 ------------------------------------ #
def test_ct064_nao_dono_nao_consegue_editar_o_servico_e_recebe_404():
    usuario = criar_usuario()
    servico = criar_servico(criar_loja(criar_outro_usuario()))

    with pytest.raises(Http404):
        enviar_formulario(views.servico_editar, {
            "nome_servico": "Invadido", "preco": "99", "descricao": "x",
        }, sessao=sessao_logada(usuario), id_servico=servico.id_servico)

    servico.refresh_from_db()
    assert (servico.nome_servico, servico.preco) == ("Entrega Express", Decimal("9.90"))


def test_ct064_nao_dono_nao_consegue_excluir_o_servico_e_recebe_404():
    usuario = criar_usuario()
    servico = criar_servico(criar_loja(criar_outro_usuario()))

    with pytest.raises(Http404):
        enviar_formulario(views.servico_excluir, sessao=sessao_logada(usuario), id_servico=servico.id_servico)

    assert Servico.objects.filter(pk=servico.pk).exists()


# ------------------------------- CT-065 ------------------------------------ #
def test_ct065_nao_dono_do_comentario_nao_altera_o_comentario_de_outro_usuario():
    """A Maria (logada) envia o formulário de avaliação: o comentário do João não pode ser tocado."""
    usuario = criar_usuario()
    outro_usuario = criar_outro_usuario()
    loja = criar_loja(usuario)
    do_joao = Avaliacao.objects.create(nota=2, comentario="Comentário do João", id_usuario=outro_usuario, id_loja=loja)

    avaliar_loja(sessao_logada(usuario), loja, 5, "A Maria tentando sobrescrever")

    do_joao.refresh_from_db()
    assert (do_joao.nota, do_joao.comentario) == (2, "Comentário do João")      # intacto
    assert Avaliacao.objects.filter(id_loja=loja).count() == 2                  # a Maria criou o PRÓPRIO comentário
    assert Avaliacao.objects.get(id_usuario=usuario).comentario == "A Maria tentando sobrescrever"


def conferir_item_inexistente_devolve_404(tipo):
    sessao = sessao_logada(criar_usuario())

    with pytest.raises(Http404):
        enviar_formulario(views.avaliacao_criar, {"nota": 5, "comentario": "x"}, sessao=sessao, tipo=tipo, id_alvo=9999)

    assert not Avaliacao.objects.exists()


def test_ct065_get_object_or_404_loja_inexistente_devolve_404():
    conferir_item_inexistente_devolve_404("loja")


def test_ct065_get_object_or_404_produto_inexistente_devolve_404():
    conferir_item_inexistente_devolve_404("produto")


def test_ct065_get_object_or_404_servico_inexistente_devolve_404():
    conferir_item_inexistente_devolve_404("servico")


def test_ct065_get_object_or_404_sessao_de_usuario_inexistente_devolve_404():
    loja = criar_loja(criar_usuario())
    sessao = nova_sessao()
    sessao["usuario_id"] = 9999                                    # sessão apontando para quem não existe

    with pytest.raises(Http404):
        avaliar_loja(sessao, loja, 5, "x")

    assert not Avaliacao.objects.exists()


def test_ct065_nao_dono_nao_consegue_excluir_comentario_de_outro_e_recebe_404():
    usuario = criar_usuario()
    outro_usuario = criar_outro_usuario()
    loja = criar_loja(usuario)
    do_joao = Avaliacao.objects.create(nota=2, comentario="Comentário do João", id_usuario=outro_usuario, id_loja=loja)

    with pytest.raises(Http404):
        enviar_formulario(views.avaliacao_excluir, sessao=sessao_logada(usuario), id_avaliacao=do_joao.pk)

    assert Avaliacao.objects.filter(pk=do_joao.pk).exists()



# ============================================================================================ #
#  TELAS (antes testadas no navegador com o Playwright)
#  O navegador conferia o que a pessoa VÊ e CLICA. Aqui conferimos o mesmo no HTML que a view
#  devolve: o texto, o campo, o botão e o endereço para onde o botão leva.
#  O JavaScript não roda aqui; por isso conferimos que o script está na página e testamos a view
#  (ou a API) que ele chama.
# ============================================================================================ #
def botao_leva_para(html, texto, rota):
    """True se existe um <button data-url="<endereço da rota>"> com esse texto (o clique usa o data-url)."""
    padrao = rf'<button[^>]*data-url="{re.escape(reverse(rota))}"[^>]*>(?:(?!</button>).)*{re.escape(texto)}'
    return re.search(padrao, html, re.S) is not None


def link_leva_para(html, texto, rota):
    """True se existe um <a href="<endereço da rota>"> com esse texto."""
    padrao = rf'<a[^>]*href="{re.escape(reverse(rota))}"[^>]*>\s*{re.escape(texto)}'
    return re.search(padrao, html, re.S) is not None


# ------------------------------- CT-001 ------------------------------------ #
def conferir_botao_inicio_leva_para_a_pagina_inicial(view, sessao=None):
    html = abrir_pagina(view, sessao=sessao).content.decode()
    assert link_leva_para(html, "Início", "index")


def test_ct001_botao_inicio_da_tela_de_suporte_leva_para_a_pagina_inicial():
    conferir_botao_inicio_leva_para_a_pagina_inicial(views.suporte)


def test_ct001_botao_inicio_da_tela_de_tutorial_leva_para_a_pagina_inicial():
    conferir_botao_inicio_leva_para_a_pagina_inicial(views.tutorial)


def test_ct001_botao_inicio_do_perfil_da_loja_leva_para_a_pagina_inicial():
    conferir_botao_inicio_leva_para_a_pagina_inicial(views.perfil_loja, sessao_logada(criar_usuario()))


def test_ct001_pagina_inicial_tem_campo_de_pesquisa_e_texto_de_ajuda():
    resposta = abrir_pagina(views.index)
    html = resposta.content.decode()

    assert resposta.status_code == 200
    assert 'name="q"' in html
    assert "Pesquise alguma loja ou produto que deseje..." in html


# ------------------------------- CT-002 ------------------------------------ #
def test_ct002_botao_minha_conta_leva_o_usuario_autenticado_ao_seu_perfil():
    usuario = criar_usuario()
    sessao = sessao_logada(usuario)

    html = abrir_pagina(views.index, sessao=sessao).content.decode()
    perfil = abrir_pagina(views.perfil_consumidor, sessao=sessao)

    assert botao_leva_para(html, "Minha conta", "perfil-consumidor")
    assert perfil.status_code == 200
    assert 'value="Maria"' in perfil.content.decode()


# ------------------------------- CT-003 ------------------------------------ #
def test_ct003_botao_do_topo_leva_o_visitante_ao_cadastro():
    html = abrir_pagina(views.index).content.decode()
    cadastro = abrir_pagina(views.cadastro)

    assert botao_leva_para(html, "Criar conta ou Entrar", "cadastro")
    assert "Minha conta" not in html                      # o botão de quem está logado não aparece
    assert cadastro.status_code == 200
    assert 'name="nome"' in cadastro.content.decode() and 'name="senha"' in cadastro.content.decode()


# ------------------------- CT-031 a CT-037 (pesquisa na tela) ------------------------- #
def cartao_clicavel(html, endereco):
    """O cartão do resultado leva ao endereço: data-url="<endereço>" (ou um link href="<endereço>")."""
    padrao = rf'(?:data-url|href)\s*=\s*["\']{re.escape(endereco)}["\']'
    return re.search(padrao, html) is not None


def pagina_com_scripts(html):
    """O HTML da tela somado ao conteúdo dos arquivos .js ligados a ela (<script src="/static/...">).
    O JavaScript pode estar dentro do HTML ou num arquivo à parte; assim o teste serve para os dois casos."""
    texto = html
    for endereco in re.findall(r'<script[^>]+src=["\']([^"\']+)["\']', html):
        if endereco.startswith("/static/"):
            arquivo = finders.find(endereco[len("/static/"):])
            if arquivo:
                with open(arquivo, encoding="utf-8") as js:
                    texto += "\n" + js.read()
    return texto


def test_ct031_pagina_de_resultados_tem_titulo_com_o_termo_e_cartao_clicavel_da_loja():
    loja = criar_loja(criar_usuario())

    html = buscar(nova_sessao(), "Padaria Central").content.decode()

    assert 'Resultados para "Padaria Central"' in html
    assert cartao_clicavel(html, reverse("InformacoesLoja", args=[loja.id_loja]))
    assert "Padaria Central" in html


def test_ct032_pagina_de_resultados_mostra_cartao_clicavel_do_produto():
    produto = criar_produto(criar_loja(criar_usuario()))

    html = buscar(nova_sessao(), "Pão Francês").content.decode()

    assert cartao_clicavel(html, reverse("InformacoesProduto", args=[produto.id_loja_id]))
    assert "Pão Francês" in html


def test_ct033_pagina_de_resultados_mostra_cartao_clicavel_do_servico():
    servico = criar_servico(criar_loja(criar_usuario()))

    html = buscar(nova_sessao(), "Entrega Express").content.decode()

    assert cartao_clicavel(html, reverse("InformacoesServico", args=[servico.id_loja_id]))
    assert "Entrega Express" in html


def test_ct034_sem_resultado_a_pagina_nao_mostra_nenhum_cartao():
    loja = criar_loja(criar_usuario())
    criar_produto(loja)
    criar_servico(loja)

    html = buscar(nova_sessao(), "zzzxxyyqq").content.decode()

    assert "Nenhum resultado encontrado" in html
    assert 'data-url="/loja/' not in html
    assert "Padaria Central" not in html and "Pão Francês" not in html


# ------------------------------- CT-010 ------------------------------------ #
def test_ct010_tela_da_loja_chama_a_api_de_cep_e_leva_o_foco_para_o_numero():
    html = abrir_pagina(views.perfil_loja, sessao=sessao_logada(criar_usuario())).content.decode()
    tela = pagina_com_scripts(html)

    assert 'name="cep"' in html and 'name="rua"' in html and 'name="numero"' in html
    assert "/api/cep/" in tela                # o script consulta a API do próprio site ao sair do campo CEP
    assert ".focus()" in tela and "numero" in tela     # preenchida a rua, o JavaScript manda o foco para o número


# ------------------------------- CT-011 ------------------------------------ #
def test_ct011_tela_da_loja_mostra_aviso_com_a_mensagem_de_erro_da_api():
    html = abrir_pagina(views.perfil_loja, sessao=sessao_logada(criar_usuario())).content.decode()
    tela = pagina_com_scripts(html)

    assert "alert(" in tela and "dados.erro" in tela        # o script mostra o erro que a API devolveu


def test_ct011_api_de_cep_inexistente_devolve_o_aviso_e_nao_devolve_rua():
    api_cep_responde(RespostaFalsa(200, {"erro": "true"}))

    resposta = abrir_pagina(views.api_cep, cep="99999999")

    assert resposta.status_code == 404
    assert resposta.json()["erro"] == "Este CEP não existe."
    assert "rua" not in resposta.json()                     # sem rua: o campo continua vazio


# ------------------------------- CT-007 / CT-012 ------------------------------------ #
def test_ct007_ct012_tela_da_loja_tem_formulario_lista_de_categorias_e_botao_salvar():
    html = abrir_pagina(views.perfil_loja, sessao=sessao_logada(criar_usuario())).content.decode()
    tela = pagina_com_scripts(html)

    for trecho in ('id="formLoja"', 'id="classifBtn"', 'id="classifName"', 'id="categoria-input"',
                   "perfil-classif-option", "Salvar Loja"):
        assert trecho in tela
    for categoria in CATEGORIAS:
        assert categoria in tela


# ------------------------- CT-038 / CT-039 / CT-040 (tela da loja) ------------------------- #
def html_da_tela_da_loja(usuario, loja):
    return abrir_pagina(views.InformacoesLoja, sessao=sessao_logada(usuario), id_loja=loja.id_loja).content.decode()


def test_ct038_tela_da_loja_tem_5_estrelas_campo_de_comentario_e_botao_enviar():
    usuario = criar_usuario()
    loja = criar_loja(usuario)

    html = html_da_tela_da_loja(usuario, loja)

    assert f'action="{reverse("avaliar-loja", args=[loja.id_loja])}"' in html
    for n in range(1, 6):
        assert f'id="estrela{n}"' in html
    assert 'id="comentario-loja"' in html and "ENVIAR COMENTÁRIO" in html


def test_ct039_estrelas_sao_obrigatorias_no_html_e_o_navegador_nao_deixa_enviar_sem_elas():
    usuario = criar_usuario()
    loja = criar_loja(usuario)

    html = html_da_tela_da_loja(usuario, loja)

    estrela5 = re.search(r'<input[^>]*id="estrela5"[^>]*>', html, re.S).group(0)
    assert 'type="radio"' in estrela5 and "required" in estrela5


def test_ct040_comentario_publicado_aparece_em_um_cartao_na_tela_da_loja():
    usuario = criar_usuario()
    loja = criar_loja(usuario)
    avaliar_loja(sessao_logada(usuario), loja, 5, "Ótimo atendimento e produtos de qualidade.")

    html = html_da_tela_da_loja(usuario, loja)

    assert re.search(r'<article class="info-comentario-card">.*?Ótimo atendimento e produtos de qualidade\.', html, re.S)


# ------------------------------- CT-014 / CT-015 ------------------------------------ #
def test_ct014_botao_produtos_abre_o_gerenciamento_de_produtos():
    usuario = criar_usuario()
    criar_loja(usuario)
    sessao = sessao_logada(usuario)

    html = abrir_pagina(views.perfil_loja, sessao=sessao).content.decode()

    assert botao_leva_para(html, "PRODUTOS", "produtos-loja")
    assert abrir_pagina(views.produtos_loja, sessao=sessao).status_code == 200


def test_ct015_botao_servicos_abre_o_gerenciamento_de_servicos():
    usuario = criar_usuario()
    criar_loja(usuario)
    sessao = sessao_logada(usuario)

    html = abrir_pagina(views.perfil_loja, sessao=sessao).content.decode()

    assert botao_leva_para(html, "SERVIÇOS", "servicos-loja")
    assert abrir_pagina(views.servicos_loja, sessao=sessao).status_code == 200


# ------------------------------- CT-050 ------------------------------------ #
def test_ct050_botao_encontrar_lojas_leva_a_tela_inicial_com_a_busca():
    sessao = sessao_logada(criar_usuario())      # sem lojas favoritas

    perfil = abrir_pagina(views.perfil_consumidor, sessao=sessao).content.decode()
    inicio = abrir_pagina(views.index, sessao=sessao).content.decode()

    assert botao_leva_para(perfil, "Encontrar lojas", "index")
    assert 'name="q"' in inicio


# --------------------- CT-052 / CT-053 / CT-054 (login e logout pela tela) --------------------- #
def test_ct052_ct053_login_e_logout_do_inicio_ao_fim():
    usuario = criar_usuario()
    sessao = nova_sessao()

    entrada = enviar_formulario(views.login, {"email": usuario.email, "senha": SENHA_VALIDA}, sessao=sessao)   # CT-053
    perfil = abrir_pagina(views.perfil_consumidor, sessao=sessao)
    assert entrada.url == reverse("perfil-consumidor")
    assert perfil.status_code == 200 and "Fazer Logout" in perfil.content.decode()

    saida = enviar_formulario(views.logout_view, sessao=sessao)                                               # CT-052
    inicio = abrir_pagina(views.index, sessao=sessao).content.decode()
    restrita = abrir_pagina(views.perfil_consumidor, sessao=sessao)
    assert saida.url == reverse("index")
    assert botao_leva_para(inicio, "Criar conta ou Entrar", "cadastro")
    assert restrita.url == reverse("login")                  # área restrita sem login → tela de login


def test_ct054_tela_de_login_mostra_a_mensagem_de_erro_na_pagina():
    usuario = criar_usuario()

    resposta = enviar_formulario(views.login, {"email": usuario.email, "senha": "SenhaErrada1"})

    html = resposta.content.decode()
    assert resposta.status_code == 200
    assert re.search(r'class="alert[^"]*"[^>]*>\s*E-mail ou senha inválidos', html)