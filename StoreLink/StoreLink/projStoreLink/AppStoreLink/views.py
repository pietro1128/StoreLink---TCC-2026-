from django.utils.http import url_has_allowed_host_and_scheme, urlsafe_base64_encode, urlsafe_base64_decode
from django.utils.encoding import force_bytes
from django.core.mail import send_mail
from django.urls import reverse
from AppStoreLink.tokens import token_recuperacao
# ^ Recuperação de senha usando Tokens
from django.db import transaction, connection
from django.shortcuts import render, redirect, get_object_or_404
from django.http import HttpResponse
from django.db.models import Q
from decimal import Decimal, InvalidOperation
from django.views.decorators.http import require_POST
from django.contrib import messages # importa mensagens de erro e sucesso
from django.contrib.auth.hashers import make_password, check_password
from AppStoreLink.models import Usuario, Loja, Endereco, Produto, Servico, LojaFavoritas, TipoUsuario, Categoria, Avaliacao # importação das classes em models
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseForbidden # ->
import re # importação de Regex: biblioteca de validações
from django.http import JsonResponse
from django.views.decorators.http import require_GET
from AppStoreLink.services import (
    consultar_cep, CepInvalido, CepNaoEncontrado, ServicoCepIndisponivel,
)
from django.core.exceptions import ValidationError
from AppStoreLink.models import validar_foto
from django.conf import settings
from django.utils.http import url_has_allowed_host_and_scheme, urlsafe_base64_encode, urlsafe_base64_decode, base36_to_int


def _erro_foto(arquivo):
    # Devolve a mensagem de erro se a foto for inválida, ou None se estiver certo
    try:
        validar_foto(arquivo)
    except ValidationError as e:
        return e.messages[0]
    return None

def index(request):
    return render(request, 'AppStoreLink/index.html')


def _loja_atual(request):
    usuario_id = request.session.get('usuario_id')
    
    if not usuario_id:
        return None
    
    return (
        Loja.objects
        .select_related('id_endereco', 'id_categoria')
        .filter(id_dono_id=usuario_id)
        .order_by('-id_loja')
        .first()
    )

def perfil_loja(request):
    
    usuario_id = request.session.get('usuario_id')
    if not usuario_id:
            messages.error(request, 'Você precisa fazer login para editar a loja.')
            return redirect('login')

    if request.method == 'POST': # -> verifica se o usuario enviou os dados usando o metodo HTTP 'POST'

        nome = request.POST.get('nome_loja') # -> cria uma variavel puxando o valor do banco
#                                   L> este valor tem que ser exatamente igual ao 'name' em perfil-loja.html
        rua = request.POST.get('rua')
        numero = request.POST.get('numero')
        cep = request.POST.get('cep')

        email = request.POST.get('email_loja')
        telefone = request.POST.get('telefone_loja')
        cnpj = request.POST.get('cnpj')
        link = request.POST.get('link_loja')
        nome_categoria = request.POST.get('categoria', '').strip() # -> era nescessario que o codigo pegue esse valor para conseguir comparar mais a frente no codigo
        nome_categoria = request.POST.get('categoria', '').strip()
        foto = request.FILES.get('foto_estabelecimento')

        try:
            dados_cep = consultar_cep(cep)
        except CepInvalido:
            messages.error(request, 'CEP inválido. Digite 8 números.')
            return render(request, 'AppStoreLink/perfil-loja.html')
        except CepNaoEncontrado:
            messages.error(request, 'Este CEP não existe.')
            return render(request, 'AppStoreLink/perfil-loja.html')
        except ServicoCepIndisponivel:
            messages.error(request, 'Não foi possível validar o CEP agora. Tente novamente em instantes.')
            return render(request, 'AppStoreLink/perfil-loja.html')

        cep = dados_cep['cep'] # grava só os 8 dígitos, num formato único

        # Validações para casos de valores Nulos:
        if not nome:
            messages.error(request, 'A loja precisa ter um nome.')
            return render(request, 'AppStoreLink/perfil-loja.html')
        
        if not rua:
            messages.error(request, 'A loja precisa ter uma localização completa.')
            return render(request, 'AppStoreLink/perfil-loja.html')
        
        if not numero:
            messages.error(request, 'A loja precisa ter uma localização completa.')
            return render(request, 'AppStoreLink/perfil-loja.html')
        
        # Validações de E-mail para loja:
        padrao_email = r'^[a-zA-Z0-9_.+-]+@(gmail|hotmail|outlook|yahoo|ymail)\.com$' # -> Argumenta um padrão com characteres finais nos emails
        if not re.match(padrao_email, email): # -> Verifica se estão nos padões argumentados estao coecidindo com as variaveis
            messages.error(request, 'O campo E-mail deve conter "@" deve conter um serviço de email e ".com"') # -> cria uma mensagen de erro
            return render(request, 'AppStoreLink/perfil-loja.html')

        if Loja.objects.filter(email_loja=email).exists(): # -> ???.objects.filter(???=???) --> busca valores por filtros argumentados
                                                     # -> .exists() --> verifica se ja existe
            messages.error(request, 'Este e-mail já está cadastrado.')
            return render(request, 'AppStoreLink/perfil-loja.html')

        # Validações de CNPJ:
        padrao_cnpj = r'^.{14,14}$' # ^.{??,??}$ -> diz que o texton precisa ter exatamente o numero de letras argumantadas
        if not re.match(padrao_cnpj, cnpj):
            messages.error(request, 'Este CNPJ deve conter exatamente 14 números.')
            return render(request, 'AppStoreLink/perfil-loja.html')

        if Loja.objects.filter(cnpj=cnpj).exists():
            messages.error(request, 'Este CNPJ ja foi cadastrado.')
            return render(request, 'AppStoreLink/perfil-loja.html')

        # Validações de Telefone para loja:
        padrao_telefone = r'^.{11,11}$'
        if not re.match(padrao_telefone, telefone):
            messages.error(request, 'Este número esta incorreto, ele deve ter exatamente 11 números.')
            return render(request, 'AppStoreLink/perfil-loja.html')

        if Loja.objects.filter(telefone_loja=telefone).exists():
            messages.error(request, 'Este telefone ja foi cadastrado.')
            return render(request, 'AppStoreLink/perfil-loja.html')

        # Validação de Categorias:
        categoria = Categoria.objects.filter(tipo_categoria=nome_categoria).first() # -> Procura no banco o registro igual ao que ele recebeu
        if categoria is None:
            messages.error(request, 'Selecione uma categoria válida.')
            return render(request, 'AppStoreLink/perfil-loja.html')
        
        # Validação de Foto:
        if foto:
            erro_foto = _erro_foto(foto)
            if erro_foto:
                messages.error(request, erro_foto)
                return render(request, 'AppStoreLink/perfil-loja.html')

        # Depois de todas as validações, cria endereço e loja:
        endereco = Endereco.objects.create(
            rua=rua,
            numero_estabelecimento=numero,
            cep=cep
        )
        # guarda os valores das variaveis dentro da tabela 'Endereco' que esta guardada dentro da variavel 'endereco'

        Loja.objects.create(
            nome_loja=nome,
            id_endereco=endereco,
            id_categoria=categoria,
            id_dono_id=usuario_id,
            email_loja=email,
            telefone_loja=telefone,
            cnpj=cnpj,
            foto_estabelecimento=foto,
            link=link
        )

        messages.success(request, 'Sua loja foi cadastrada com sucesso!')
        return redirect('perfil-loja')

    # TODO: trocar pela loja do usuário logado quando existir o vínculo Usuario↔Loja
    loja = _loja_atual(request)

    return render(request, 'AppStoreLink/perfil-loja.html', {'loja': loja})

def perfil_consumidor(request):
    usuario_id = request.session.get('usuario_id')

    if not usuario_id:
        messages.error(request, 'Você precisa fazer login para acessar esta página.')
        return redirect('login')

    usuario = get_object_or_404(Usuario, id_usuario=usuario_id)
    loja_fav = LojaFavoritas.objects.filter(id_usuario=usuario).select_related('id_loja')

    return render(
        request,
        'AppStoreLink/perfil-consumidor.html',
        {'chave_perf_consm': usuario, 'loja_fav': loja_fav}
    )


@require_POST
def editar_consumidor(request):
    usuario_id = request.session.get('usuario_id') # -> busca o 'id' que o usuario esta usando
                                                   # -> ele precisa buscar o 'id' para que ele saiba exatamente qual é o usuario
    usuario = get_object_or_404(Usuario, id_usuario=usuario_id) # -> busca um registro no banco, se não achar ele da 'erro 404'

    nome = request.POST.get('nome', '').strip()
    sobrenome = request.POST.get('sobrenome', '').strip() or None
    foto = request.FILES.get('foto')
    erro_foto = None

    if not nome:
        messages.error(request, 'O consumidor precisa ter um nome.')
        return redirect('perfil-consumidor')
    
    if foto:
        erro_foto = _erro_foto(foto)
        if erro_foto:
            messages.error(request, erro_foto)
            return redirect('perfil-consumidor')
    usuario.foto = foto

    usuario.nome = nome
    usuario.sobrenome = sobrenome
    usuario.save()

    messages.success(request, 'Seu perfil foi atualizado com sucesso!')
    return redirect('perfil-consumidor')


def cadastro(request):
    if request.method == 'POST':
        nome = request.POST.get('nome', '').strip()
        sobrenome = request.POST.get('sobrenome', '').strip() or None # -> 'or None': diz que pode *também* receber valores vazios/'None'
        email = request.POST.get('email', '').strip()
        senha = request.POST.get('senha', '')
        telefone = request.POST.get('telefone', '').strip() or None
        cpf = request.POST.get('cpf', '').strip() or None
        id_tipo_usuario = request.POST.get('id_tipo_usuario')

        # Validação de e-mail (somente Gmail)
        padrao_email = r'^[a-zA-Z0-9_.+-]+@(gmail|hotmail|outlook|yahoo|ymail)\.com$' # -> Argumenta um padrão com characteres finais nos emails
        if not re.match(padrao_email, email):
            messages.error(request, 'O campo E-mail deve conter "@" deve conter um serviço de email e ".com"')
            return render(request, 'registration/cadastro.html')

        if Usuario.objects.filter(email=email).exists():
            messages.error(request, 'Este e-mail já está cadastrado.')
            return render(request, 'registration/cadastro.html')

        # Validação de senha (mínimo 8 caracteres, maiúscula, minúscula e número)
        padrao_senha = r'^(?=.*[a-z])(?=.*[A-Z])(?=.*\d).{8,}'
        """
        >> r'^(?=.*[a-z])(?=.*[A-Z])(?=.*\d).{8,}' <<: Esta linha exige pelo menos (8 char, letra min, letra max e um num)
        >> ^ <<: começa a str
        >> (?=.*...) <<: Lookahead 'verifica se a condição CHAR escrita esta em algum lugar no texto'
        """

        if not re.match(padrao_senha, senha):
            messages.error(request, 'A senha precisa conter no mínimo 8 caracteres, letra maiúscula, minúscula e número.')
            return render(request, 'registration/cadastro.html')

        # Validação de CPF (só roda se o usuário informou, já que é opcional)
        if cpf:
            padrao_cpf = r'^\d{11}$'

            if not re.match(padrao_cpf, cpf):
                messages.error(request, 'O CPF deve ter exatamente 11 números.')
                return render(request, 'registration/cadastro.html')

            if Usuario.objects.filter(cpf=cpf).exists():
                messages.error(request, 'Este CPF já está cadastrado.')
                return render(request, 'registration/cadastro.html')

        usuario = Usuario( # -> Esta criando um objeto a partir do modelo do banco
            nome=nome,
            sobrenome=sobrenome,
            email=email,
            senha=make_password(senha),
            telefone=telefone,
            cpf=cpf,
            id_tipo_usuario_id=id_tipo_usuario,
        )
        usuario.save() # -> Salva os valores concedidos dentro do banco

        messages.success(request, 'Cadastro realizado com sucesso! Faça login para continuar.') # -> retorna uma mensagem de sucesso caso passe por todos os campos
        return redirect('login')

    return render(request, 'registration/cadastro.html')


@require_GET
def api_cep(request, cep):
    """Endpoint JSON usado pelo front-end para autocompletar o endereço."""

    try:
        endereco = consultar_cep(cep)
    except CepInvalido:
        return JsonResponse({'erro': 'CEP inválido. Digite 8 números.'}, status=400)
    except CepNaoEncontrado:
        return JsonResponse({'erro': 'Este CEP não existe.'}, status=404)
    except ServicoCepIndisponivel:
        return JsonResponse({'erro': 'Não foi possível consultar o CEP agora. Tente novamente.'}, status=503)

    return JsonResponse(endereco)


def login(request):
    if request.method == 'POST':
        email = request.POST.get('email', '').strip()
        senha = request.POST.get('senha', '')

        padrao_email = r'^[a-zA-Z0-9_.+-]+@(gmail|hotmail|outlook|yahoo|ymail)\.com$' # -> Argumenta um padrão com characteres finais nos emails
        if not re.match(padrao_email, email): # -> Verifica se estão nos padões argumentados estao coecidindo com as variaveis
            messages.error(request, 'O campo E-mail deve conter "@" deve conter um serviço de email e ".com"') # -> cria uma mensagen de erro
            return render(request, 'registration/login.html')

        try:
            usuario = Usuario.objects.get(email=email)
        except Usuario.DoesNotExist:
            messages.error(request, 'E-mail ou senha inválidos.')
            return render(request, 'registration/login.html')

        if check_password(senha, usuario.senha):
            request.session['usuario_id'] = usuario.id_usuario
            messages.success(request, f'Bem-vindo, {usuario.nome}!')
            return redirect('perfil-consumidor')
        else:
            messages.error(request, 'E-mail ou senha inválidos.')

    return render(request, 'registration/login.html')


def recuperar_senha(request):
    # Passo 1 (Usuario.email -> Pag.Redefinição)
    if request.method == 'POST':
        email = request.POST.get('email', '').strip()
        usuario = Usuario.objects.filter(email=email).first()

        if usuario:
            uid = urlsafe_base64_encode(force_bytes(usuario.pk))
            token = token_recuperacao.make_token(usuario)
            link = request.build_absolute_uri(
                reverse('redefinir-senha', kwargs={'uidb64': uid, 'token': token})
            )
            
            if settings.DEBUG:
                print(f'\n[DEV] Link de redefinição: {link}\n')   # <- NOVO

            send_mail(
                subject='StoreLink - Redefinição de senha',
                message=(
                    f'Olá, {usuario.nome}!\n\n'
                    f'Para criar uma nova senha, acesse o link abaixo:\n{link}\n\n'
                    'O link expira em 1 hora. Se não foi você, ignore este e-mail.'
                ),
                from_email=None,  # usa o DEFAULT_FROM_EMAIL
                recipient_list=[usuario.email],
            )

        # Mesma mensagem existindo ou não o e-mail (não revela quem tem conta)
        messages.success(request, 'Se este e-mail estiver cadastrado, enviamos um link para redefinir a senha.')
        return redirect('login')

    return render(request, 'registration/recuperar-senha.html')


def redefinir_senha(request, uidb64, token):
    # Passo 2 (Link(Pag.Recuperar_senha) -> Usuario(Pag.Redefinição))
    try:
        id_usuario = urlsafe_base64_decode(uidb64).decode()
        usuario = Usuario.objects.filter(pk=id_usuario).first()
    except (TypeError, ValueError, OverflowError):
        usuario = None

    print('USUARIO ENCONTRADO:', usuario)
    if usuario:
        try:
            idade = token_recuperacao._num_seconds(token_recuperacao._now()) - base36_to_int(token.split('-')[0])
        except ValueError:
            idade = 'token mal formado'
        print('IDADE DO LINK (segundos):', idade)
        print('TOKEN VALIDO?:', token_recuperacao.check_token(usuario, token))

    if usuario is None or not token_recuperacao.check_token(usuario, token):
        messages.error(request, 'Este link é inválido ou expirou. Solicite um novo.')
        return redirect('recuperar-senha')

    if request.method == 'POST':
        nova_senha = request.POST.get('nova_senha', '')
        confirmar_senha = request.POST.get('confirmar_senha', '')

        if nova_senha != confirmar_senha:
            messages.error(request, 'As senhas não estão iguais nos dois campos.')
            return render(request, 'registration/redefinir-senha.html')

        # Mesma regra do cadastro
        padrao_senha = r'^(?=.*[a-z])(?=.*[A-Z])(?=.*\d).{8,}'
        if not re.match(padrao_senha, nova_senha):
            messages.error(request, 'A senha precisa conter no mínimo 8 caracteres, letra maiúscula, minúscula e número.')
            return render(request, 'registration/redefinir-senha.html')

        usuario.senha = make_password(nova_senha)
        usuario.save()  # a senha mudou, então o token deste link deixa de valer

        messages.success(request, 'Senha alterada com sucesso! Faça login.')
        return redirect('login')

    return render(request, 'registration/redefinir-senha.html')

def buscar(request):
    query = request.GET.get('q', '').strip()

    lojas = Loja.objects.none()
    produtos = Produto.objects.none()
    servicos = Servico.objects.none()

    if query:
        lojas = Loja.objects.filter(
            Q(nome_loja__icontains=query) |
            Q(id_categoria__tipo_categoria__icontains=query)
        ).select_related('id_endereco', 'id_categoria')

        produtos = Produto.objects.filter(
            Q(nome_produto__icontains=query) |
            Q(descricao__icontains=query) |
            Q(id_categoria__tipo_categoria__icontains=query) |
            Q(id_loja__nome_loja__icontains=query)
        ).select_related('id_loja', 'id_categoria')

        servicos = Servico.objects.filter(
            Q(nome_servico__icontains=query) |
            Q(descricao__icontains=query) |
            Q(id_loja__nome_loja__icontains=query)
        ).select_related('id_loja')

    total_resultados = lojas.count() + produtos.count() + servicos.count()

    contexto = {
        'query': query,
        'lojas': lojas,
        'produtos': produtos,
        'servicos': servicos,
        'total_resultados': total_resultados,
    }

    return render(request, 'AppStoreLink/buscar.html', contexto)


def CatAlimentos(request):
    lojas = Loja.objects.filter(
        id_categoria__tipo_categoria='Alimentos'
    ).select_related('id_endereco', 'id_categoria')

    contexto = {
        'categoria': 'Alimentos',
        'lojas': lojas,
    }

    return render(request, 'AppStoreLink/CatAlimentos.html', contexto)


def CatModa(request):
    lojas = Loja.objects.filter(
        id_categoria__tipo_categoria='Moda'
    ).select_related('id_endereco', 'id_categoria')

    contexto = {
        'categoria': 'Moda',
        'lojas': lojas,
    }

    return render(request, 'AppStoreLink/CatModa.html', contexto)


def CatEsportes(request):
    lojas = Loja.objects.filter(
        id_categoria__tipo_categoria='Esportes'
    ).select_related('id_endereco', 'id_categoria')

    contexto = {
        'categoria': 'Esportes',
        'lojas': lojas,
    }

    return render(request, 'AppStoreLink/CatEsportes.html', contexto)


def CatConstrucao(request):
    lojas = Loja.objects.filter(
        id_categoria__tipo_categoria='Construção'
    ).select_related('id_endereco', 'id_categoria')

    contexto = {
        'categoria': 'Construção',
        'lojas': lojas,
    }

    return render(request, 'AppStoreLink/CatConstrucao.html', contexto)


def CatSaude(request):
    lojas = Loja.objects.filter(
        id_categoria__tipo_categoria='Saúde'
    ).select_related('id_endereco', 'id_categoria')

    contexto = {
        'categoria': 'Saúde',
        'lojas': lojas,
    }

    return render(request, 'AppStoreLink/CatSaude.html', contexto)


def CatPets(request):
    lojas = Loja.objects.filter(
        id_categoria__tipo_categoria='Pets'
    ).select_related('id_endereco', 'id_categoria')

    contexto = {
        'categoria': 'Pets',
        'lojas': lojas,
    }

    return render(request, 'AppStoreLink/CatPets.html', contexto)


def CatAmbiente(request):
    lojas = Loja.objects.filter(
        id_categoria__tipo_categoria='Ambiente'
    ).select_related('id_endereco', 'id_categoria')

    contexto = {
        'categoria': 'Ambiente',
        'lojas': lojas,
    }

    return render(request, 'AppStoreLink/CatAmbiente.html', contexto)


def CatTecnologia(request):
    lojas = Loja.objects.filter(
        id_categoria__tipo_categoria='Tecnologia'
    ).select_related('id_endereco', 'id_categoria')

    contexto = {
        'categoria': 'Tecnologia',
        'lojas': lojas,
    }

    return render(request, 'AppStoreLink/CatTecnologia.html', contexto)


def CatBeleza(request):
    lojas = Loja.objects.filter(
        id_categoria__tipo_categoria='Beleza'
    ).select_related('id_endereco', 'id_categoria')

    contexto = {
        'categoria': 'Beleza',
        'lojas': lojas,
    }

    return render(request, 'AppStoreLink/CatBeleza.html', contexto)


def CatOutros(request):
    lojas = Loja.objects.filter(
        id_categoria__tipo_categoria='Outros'
    ).select_related('id_endereco', 'id_categoria')

    contexto = {
        'categoria': 'Outros',
        'lojas': lojas,
    }

    return render(request, 'AppStoreLink/CatOutros.html', contexto)


def suporte(request):
    return render(request, 'AppStoreLink/suporte.html')


def _validar_nome_preco(nome, preco_txt, rotulo='produto'):
    """Valida nome e preço. Devolve (lista_de_erros, preco_como_Decimal)."""

    erros = []

    if not nome:
        erros.append(f'O nome do {rotulo} é obrigatório.')
    elif len(nome) > 100:
        erros.append('O nome deve ter no máximo 100 caracteres.')

    preco = None

    try:
        preco = Decimal(preco_txt)

        if not preco.is_finite() or preco <= 0:
            erros.append('O preço deve ser um número maior que zero.')
        elif preco > Decimal('99999999.99'):
            erros.append('O preço informado é alto demais.')
        else:
            preco = preco.quantize(Decimal('0.01'))

    except InvalidOperation:
        erros.append('Informe um preço válido (exemplo: 12,50).')

    return erros, preco


def produtos_loja(request):
    # TODO: quando existir o vínculo Usuário↔Loja, filtrar só os produtos da loja do usuário logado
    loja = _loja_atual(request)
    produtos = Produto.objects.filter(id_loja=loja)
    categorias = Categoria.objects.all()

    return render(request, 'AppStoreLink/produtos-loja.html', {
        'loja': loja,
        'produtos': produtos,
        'categorias': categorias,
    })


@require_POST
def produto_excluir(request, id_produto):
    usuario_id = request.session.get('usuario_id')

    if not usuario_id:
        messages.error(request, 'Você precisa fazer login para excluir o produto.')
        return redirect('login')

    produto = get_object_or_404(
        Produto,
        id_produto=id_produto,
        id_loja__id_dono_id=usuario_id,
    )

    nome = produto.nome_produto
    produto.delete()

    messages.success(request, f'O produto "{nome}" foi excluído.')
    return _voltar(request)


@require_POST
def produto_criar(request):
    if not request.session.get('usuario_id'):
        messages.error(request, 'Você precisa fazer login para excluir o produto.')
        return redirect('login')
    
    nome = request.POST.get('nome_produto', '').strip()
    preco_txt = request.POST.get('preco_produto', '').strip().replace(',', '.')
    descricao = request.POST.get('descricao_produto', '').strip()
    id_categoria = request.POST.get('id_categoria', '')
    foto = request.FILES.get('foto')
    erro_foto = None

    erros, preco = _validar_nome_preco(nome, preco_txt)
    
    if foto:
        erro_foto = _erro_foto(foto)
        if erro_foto:
            erros.append(erro_foto)

    # A categoria é obrigatória no model e o POST pode ser forjado, então confere no banco
    categoria = None

    if id_categoria.isdigit():
        categoria = Categoria.objects.filter(id_categoria=id_categoria).first()

    if categoria is None:
        erros.append('Selecione uma categoria válida.')

    # TODO: trocar pela loja do dono logado quando existir o vínculo Usuário↔Loja
    loja = _loja_atual(request)

    if loja is None:
        erros.append('Cadastre uma loja antes de cadastrar produto.')

    if erros:
        for erro in erros:
            messages.error(request, erro)

        return redirect('produtos-loja')

    Produto.objects.create(
        nome_produto=nome,
        preco=preco,
        descricao=descricao or None,
        id_loja=loja,
        id_categoria=categoria,
        foto=foto,
    )

    messages.success(request, 'Produto cadastrado com sucesso!')
    return redirect('produtos-loja')


@require_POST
def produto_editar(request, id_produto):
    usuario_id = request.session.get('usuario_id')

    if not usuario_id:
        messages.error(request, 'Você precisa fazer login para editar o produto.')
        return redirect('login')

    produto = get_object_or_404(
        Produto,
        id_produto=id_produto,
        id_loja__id_dono_id=usuario_id,
    )
    
    nome = request.POST.get('nome_produto', '').strip()
    preco_txt = request.POST.get('preco_produto', '').strip().replace(',', '.')
    descricao = request.POST.get('descricao_produto', '').strip()
    foto = request.FILES.get('foto')
    erro_foto = None

    erros, preco = _validar_nome_preco(nome, preco_txt)
    
    if foto:
        erro_foto = _erro_foto(foto)
        if erro_foto:
            erros.append(erro_foto)

    if erros:
        for erro in erros:
            messages.error(request, erro)

        return _voltar(request)

    produto.nome_produto = nome
    produto.preco = preco
    produto.descricao = descricao or None
    if foto:
        produto.foto = foto
    produto.save()

    messages.success(request, 'Produto atualizado com sucesso!')
    return _voltar(request)


def servicos_loja(request):
    # ALTERADO: a lista de serviços foi movida para o topo da função.
    # Antes ela ficava só no final, mas agora também precisamos dela no
    # caso de erro de validação (para recarregar a página com os cards).

    loja = _loja_atual(request)
    servicos = Servico.objects.filter(id_loja=loja)

    if request.method == 'POST':
        nome_servico = request.POST.get('nome_servico', '').strip() # strip(): tira espaços

        # ALTERADO: antes era só .strip(). Agora o .replace(',', '.') que corrige o erro que falei no resumo
        # (o nome da variável mudou de 'preco' para 'preco_txt' porque aqui
        # ela ainda é TEXTO; o número de verdade fica na variável 'preco')
        preco_txt = request.POST.get('preco', '').strip().replace(',', '.')
        descricao = request.POST.get('descricao', '').strip()
        foto = request.FILES.get('foto')
        erro_foto = None
        # NOVO: lista que acumula os erros encontrados. Só salvamos no banco se ela terminar vazia.
        erros = []

        if not nome_servico:
            erros.append('O nome do serviço é obrigatório.')
        elif len(nome_servico) > 100:
            erros.append('O nome deve ter no máximo 100 caracteres.')

        # Decimal é o tipo mais recomendado para dinheiro, e não o float
        preco = None

        try:
            preco = Decimal(preco_txt) # levanta InvalidOperation se for "abc" ou vazio

            # is_finite() barra valores como "nan" e "infinity", que o Decimal
            # aceita como texto mas não servem como preço.
            if not preco.is_finite() or preco <= 0:
                erros.append('O preço deve ser um número maior que zero.')

            # 99999999.99 é o maior valor que cabe em DecimalField(10, 2)
            elif preco > Decimal('99999999.99'):
                erros.append('O preço informado é alto demais.')

            else:
                # força exatamente 2 casas decimais (6.7 vira 6.70)
                preco = preco.quantize(Decimal('0.01'))

        except InvalidOperation:
            erros.append('Informe um preço válido (exemplo: 50,00).')
        # MANTIDO da versão original: pega a primeira loja do banco.
        # Atenção: isso coloca TODO serviço na mesma loja, não importa quem cadastrou.
        # É uma limitação conhecida, só dá para resolver quando existir o vínculo Usuario -> Loja no banco.
        # TODO: trocar pela loja do usuário logado.

        if foto:
            erro_foto = _erro_foto(foto)
            if erro_foto:
                erros.append(erro_foto)

        if loja is None:
            erros.append('Cadastre uma loja antes de cadastrar serviço.')

        # NOVO: se achou algum problema, mostra as mensagens e NÃO salva.
        # Usamos render (e não redirect) para recarregar a página direto.
        if erros:
            for erro in erros:
                messages.error(request, erro)

            return render(request, 'AppStoreLink/servicos-loja.html', {
                'loja': loja,
                'servicos': servicos
            })

        Servico.objects.create(
            nome_servico=nome_servico,
            preco=preco, # ALTERADO: agora é um Decimal, não mais o texto cru
            # ALTERADO: o campo descricao aceita nulo no model; texto vazio
            # ('') é salvo como None para manter o banco consistente.
            descricao=descricao or None,
            id_loja=loja,
            foto=foto,
        )

        messages.success(request, 'Serviço cadastrado com sucesso!')
        return redirect('servicos-loja') # redirect evita reenviar o form ao apertar F5

    # IMPORTANTE: este return fica alinhado com o 'if' de cima, FORA dele.
    # Se ele ficar dentro do 'if request.method == POST', a página não abre
    # por GET e dá "view retornou None".
    return render(request, 'AppStoreLink/servicos-loja.html', {
        'loja': loja,
        'servicos': servicos
    })


# ============================================================================
# RESUMO DAS ALTERAÇÕES
#
# Problema: quando cadastra um serviço com preço "6,70", o sistema dava erro
# de validação (ValidationError) e mostrava a tela de erro do Django.
#
# Causa: o preço ia direto do formulário para o banco como TEXTO. O banco
# espera um número decimal com ponto ("6.70"), e o brasileiro digita com
# vírgula ("6,70"). Preço vazio ou com letras quebrava do mesmo jeito.
#
# O que foi feito:
#   1. Converter o preço de texto para número (Decimal) antes de salvar.
#   2. Aceitar vírgula e ponto no preço.
#   3. Validar nome e preço, mostrando mensagem de erro em vez de quebrar.
#   4. Juntar todas as mensagens de erro numa lista (o usuário vê todos os
#      problemas de uma vez, não um por vez).
# ============================================================================


@require_POST
def loja_editar(request, id_loja):
    usuario_id = request.session.get('usuario_id')

    if not usuario_id:
        messages.error(request, 'Você precisa fazer login para editar a loja.')
        return redirect('login')

    loja = get_object_or_404(
        Loja.objects.select_related('id_endereco'),
        id_loja=id_loja,
        id_dono_id=usuario_id,
    )

    nome = request.POST.get('nome_loja') # -> cria uma variavel puxando o valor do banco
#                                   L> este valor tem que ser exatamente igual ao 'name' em perfil-loja.html
    rua = request.POST.get('rua')
    numero = request.POST.get('numero')
    cep = request.POST.get('cep')

    email = request.POST.get('email_loja')
    telefone = request.POST.get('telefone_loja')
    cnpj = request.POST.get('cnpj')
    link = request.POST.get('link_loja')
    nome_categoria = request.POST.get('categoria', '').strip() # -> era nescessario que o codigo pegue esse valor para conseguir comparar mais a frente no codigo
    print('RECEBIDA:', repr(nome_categoria))
    print('NO BANCO:', list(Categoria.objects.values_list('tipo_categoria', flat=True)))
    
    foto = request.FILES.get('foto_estabelecimento')
    erro_foto = None

    erros = []

    if not nome:
        erros.append('O nome da loja é obrigatorio.')
        
    if foto:
        erro_foto = _erro_foto(foto)
        if erro_foto:
            messages.error(request, erro_foto)
            return redirect('InformacoesLoja', id_loja=loja.id_loja)

    try:
        dados_cep = consultar_cep(cep)
    except CepInvalido:
        messages.error(request, 'CEP inválido. Digite 8 números.')
        return render(request, 'AppStoreLink/perfil-loja.html')
    except CepNaoEncontrado:
        messages.error(request, 'Este CEP não existe.')
        return render(request, 'AppStoreLink/perfil-loja.html')
    except ServicoCepIndisponivel:
        messages.error(request, 'Não foi possível validar o CEP agora. Tente novamente em instantes.')
        return render(request, 'AppStoreLink/perfil-loja.html')

    cep = dados_cep['cep'] # grava só os 8 dígitos, num formato único

    if not nome:
        messages.error(request, 'A loja precisa ter um nome.')
        return render(request, 'AppStoreLink/perfil-loja.html')
    
    if not rua:
        messages.error(request, 'A loja precisa ter uma localização completa.')
        return render(request, 'AppStoreLink/perfil-loja.html')
    
    if not numero:
        messages.error(request, 'A loja precisa ter uma localização completa.')
        return render(request, 'AppStoreLink/perfil-loja.html')
    
    # Validações de E-mail para loja:
    padrao_email = r'^[a-zA-Z0-9_.+-]+@(gmail|hotmail|outlook|yahoo|ymail)\.com$' # -> Argumenta um padrão com characteres finais nos emails
    if not re.match(padrao_email, email): # -> Verifica se estão nos padões argumentados estao coecidindo com as variaveis
        messages.error(request, 'O campo E-mail deve conter "@" deve conter um serviço de email e ".com"') # -> cria uma mensagen de erro
        return render(request, 'AppStoreLink/perfil-loja.html')

    # Validações de CNPJ:
    padrao_cnpj = r'^.{14,14}$' # ^.{??,??}$ -> diz que o texton precisa ter exatamente o numero de letras argumantadas

    if not re.match(padrao_cnpj, cnpj):
        messages.error(request, 'Este CNPJ deve conter exatamente 14 números.')
        return render(request, 'AppStoreLink/perfil-loja.html')

    # Validações de Telefone para loja:
    padrao_telefone = r'^.{11,11}$'

    if not re.match(padrao_telefone, telefone):
        messages.error(request, 'Este número esta incorreto, ele deve ter exatamente 11 números.')
        return render(request, 'AppStoreLink/perfil-loja.html')

    # Validação de Categorias:
    categoria = Categoria.objects.filter(tipo_categoria=nome_categoria).first() # -> Procura no banco o registro igual ao que ele recebeu

    if categoria is None:
        messages.error(request, 'Selecione uma categoria válida.')
        return render(request, 'AppStoreLink/perfil-loja.html')
    
    # Depois de todas as validações, edita endereço e loja:
    with transaction.atomic():
        endereco = loja.id_endereco
        endereco.rua = rua
        endereco.numero_estabelecimento = numero
        endereco.cep = cep
        endereco.save()

        loja.nome_loja = nome
        loja.id_categoria = categoria
        loja.email_loja = email
        loja.telefone_loja = telefone
        loja.cnpj = cnpj
        loja.link = link
        if foto:
            loja.foto_estabelecimento = foto
        loja.save()

    messages.success(request, 'Sua loja foi atualizada com sucesso!')
    return redirect('InformacoesLoja', id_loja=loja.id_loja)

    # TODO: trocar pela loja do usuário logado quando existir o vínculo Usuario <-> Loja


@require_POST
def servico_editar(request, id_servico):
    usuario_id = request.session.get('usuario_id')

    if not usuario_id:
        messages.error(request, 'Você precisa fazer login para editar o serviço.')
        return redirect('login')

    servico = get_object_or_404(
        Servico,
        id_servico=id_servico,
        id_loja__id_dono_id=usuario_id,
    )

    nome = request.POST.get('nome_servico', '').strip()
    preco_txt = request.POST.get('preco', '').strip().replace(',', '.')
    descricao = request.POST.get('descricao', '').strip()
    foto = request.FILES.get('foto')
    erro_foto = None

    erros, preco = _validar_nome_preco(nome, preco_txt, 'servico') # -> puxa a função de validar preços

    if foto:
        erro_foto = _erro_foto(foto)
        if erro_foto:
            erros.append(erro_foto)

    if erros: # -> verifica erros da tal função
        for erro in erros:
            messages.error(request, erro)

        return redirect('InformacoesServico', id_loja=servico.id_loja_id)

    servico.nome_servico = nome
    servico.preco = preco
    servico.descricao = descricao or None
    if foto:
        servico.foto = foto
    servico.save() # -> salva novamente os dados

    messages.success(request, 'Serviço atualizado com sucesso!')
    return redirect('InformacoesServico', id_loja=servico.id_loja_id)

# 'id_loja=servico.id_loja_id': trabalha com as chaves Primarias e Estrangeiras de 'loja' para saber qual serviço (alterado no método) pertence a qual loja


@require_POST
def servico_excluir(request, id_servico):
    usuario_id = request.session.get('usuario_id')

    if not usuario_id:
        messages.error(request, 'Você precisa fazer login para excluir o serviço.')
        return redirect('login')

    servico = get_object_or_404(
        Servico,
        id_servico=id_servico,
        id_loja__id_dono_id=usuario_id,
    )

    nome = servico.nome_servico
    id_loja = servico.id_loja_id
    servico.delete()

    messages.success(request, f'O serviço "{nome}" foi excluído.')
    return redirect('InformacoesServico', id_loja=id_loja)


@require_POST # -> so deixa executar a função se a requisição usar o metodo HTTP 'POST'
def favoritar_loja(request, id_loja):
    usuario_id = request.session.get('usuario_id') # -> consulta a sessão para saber qual usuario esta conectado

    if not usuario_id: # -> verifica se esta desconectado
        messages.error(request, 'Você precisa fazer login para favorizar uma loja.')
        return redirect('login')

    usuario = get_object_or_404(Usuario, id_usuario=usuario_id) # -> procura o usuario registrado no banco e guarda o valor na variavel 'usuario'
    loja = get_object_or_404(Loja, id_loja=id_loja)

    favorita, criada = LojaFavoritas.objects.get_or_create( # -> verifica de o usuario ja favoritou ou não a loja
        id_usuario=usuario, # -> indica o 'usuario' que favoritou a 'loja'
        id_loja=loja,
    )

    if not criada:
        favorita.delete() # -> remove o favorito quando apertar no botao de uma loja ja favoritada
        #           L> '.delete()': deleta o registro do banco

    return redirect(request.META.get('HTTP_REFERER', 'perfil-consumidor')) # -> redireciona para a pagina que veio, caso contrario ele redireciona para 'perfil-consumidor'


@require_POST
def loja_excluir(request, id_loja):
    usuario_id = request.session.get('usuario_id')

    if not usuario_id:
        messages.error(request, 'Você precisa fazer login para excluir uma loja.')
        return redirect('login')

    loja = get_object_or_404(Loja, id_loja=id_loja, id_dono_id=usuario_id)

    # logado é o dono da loja antes de permitir a exclusão.

    nome = loja.nome_loja
    endereco = loja.id_endereco

    # atomic: ou apaga tudo, ou não apaga nada (se der erro no meio, desfaz)
    with transaction.atomic():
        loja.delete() # CASCADE apaga produtos, serviços e favoritos da loja

        # Limpa o endereço órfão, mas só se nenhuma outra loja usar o mesmo
        if not Loja.objects.filter(id_endereco=endereco).exists():
            endereco.delete()

    messages.success(request, f'A loja "{nome}" foi excluída.')
    return redirect('perfil-loja')


def _voltar(request):
    """Volta para a página de onde veio o formulário"""

    destino = request.META.get('HTTP_REFERER')

    if destino and url_has_allowed_host_and_scheme(destino, allowed_hosts={request.get_host()}):
        return redirect(destino)

    return redirect('index')

# Função de verificação de dono:
def _eh_dono(request, loja):
    usuario_id = request.session.get('usuario_id')
    return usuario_id is not None and loja.id_dono_id == usuario_id

@require_POST
def loja_foto_atualizar(request, id_loja):
    usuario_id = request.session.get('usuario_id')

    if not usuario_id:
        messages.error(request, 'Você precisa fazer login para alterar a foto da loja.')
        return redirect('login')

    loja = get_object_or_404(Loja, id_loja=id_loja, id_dono_id=usuario_id)

    if request.POST.get('remover_foto') == '1':
        if loja.foto_estabelecimento:
            loja.foto_estabelecimento.delete(save=False)
            loja.foto_estabelecimento = None
            loja.save(update_fields=['foto_estabelecimento'])

        messages.success(request, 'Imagem da loja removida com sucesso!')
        return _voltar(request)

    foto = request.FILES.get('foto_estabelecimento')

    if not foto:
        messages.error(request, 'Selecione uma imagem para a loja.')
        return _voltar(request)

    erro_foto = _erro_foto(foto)
    if erro_foto:
        messages.error(request, erro_foto)
        return _voltar(request)

    if loja.foto_estabelecimento:
        loja.foto_estabelecimento.delete(save=False)

    loja.foto_estabelecimento = foto
    loja.save(update_fields=['foto_estabelecimento'])

    messages.success(request, 'Imagem da loja atualizada com sucesso!')
    return _voltar(request)

@require_POST
def avaliacao_criar(request, tipo, id_alvo):
    # tipo vem da URL ('loja', 'produto' ou 'servico'): diz qual FK preencher
    modelos = {
        'loja': (Loja, 'id_loja'),
        'produto': (Produto, 'id_produto'),
        'servico': (Servico, 'id_servico'),
    }

    modelo, campo = modelos[tipo]

    # Quem avalia vem da sessão do login manual
    usuario_id = request.session.get('usuario_id')

    if not usuario_id:
        messages.error(request, 'Você precisa fazer login para avaliar.')
        return redirect('login')

    usuario = get_object_or_404(Usuario, pk=usuario_id) #???(pk): funciona mesmo com as chaves primárias customizadas (id_loja, id_produto...), então não depende do nome delas.
    alvo = get_object_or_404(modelo, pk=id_alvo)

    comentario = request.POST.get('comentario' or '(Sem comentário)').strip()

    try:
        nota = int(request.POST.get('nota', ''))
    except ValueError:
        nota = None

    erros = []

    if nota is None or not 1 <= nota <= 5:
        erros.append('A nota deve ser um número de 1 a 5.')

    if len(comentario) > 1000:
        erros.append('O comentário deve ter no máximo 1000 caracteres.')

    if erros:
        for erro in erros:
            messages.error(request, erro)

        return _voltar(request)

    # update_or_create: se este usuário já avaliou este alvo, atualiza;
    # se não, cria. Assim cada pessoa tem no máximo 1 avaliação por alvo.
    Avaliacao.objects.update_or_create(
        id_usuario=usuario,
        **{campo: alvo},
        defaults={'nota': nota, 'comentario': comentario or '(Sem comentário)'},
    )

    messages.success(request, 'Avaliação salva com sucesso!')
    return _voltar(request)

@require_POST
def avaliacao_excluir(request, id_avaliacao):
    usuario_id = request.session.get('usuario_id')

    if not usuario_id:
        messages.error(request, 'Você precisa fazer login para excluir o comentário.')
        return redirect('login')

    avaliacao = get_object_or_404(
        Avaliacao,
        pk=id_avaliacao,
        id_usuario_id=usuario_id,
    )
    
    avaliacao.delete()

    messages.success(request, 'Comentário excluído com sucesso!')
    return _voltar(request)

# region PÁGINAS DE INFORMAÇÕES

def InformacoesLoja(request, id_loja):
    loja = get_object_or_404(
        Loja.objects.select_related(
            'id_endereco',
            'id_categoria'
        ),
        id_loja=id_loja
    )

    avaliacoes = Avaliacao.objects.filter(
        id_loja=loja
    ).select_related(
        'id_usuario'
    ).order_by(
        '-id'
    )

    contexto = {
        'loja': loja,
        'avaliacoes': avaliacoes,
        'categorias': Categoria.objects.all(),
        'eh_dono': _eh_dono(request, loja),
    }

    return render(
        request,
        'AppStoreLink/InformacoesLoja.html',
        contexto
    )


def InformacoesProduto(request, id_loja):
    loja = get_object_or_404(
        Loja.objects.select_related(
            'id_categoria'
        ),
        id_loja=id_loja
    )

    produtos = Produto.objects.filter(
        id_loja=loja
    ).select_related(
        'id_categoria'
    ).order_by(
        'id_produto'
    )

    usuario_id = request.session.get('usuario_id')

    contexto = {
        'loja': loja,
        'produtos': produtos,
        'usuario_logado': bool(usuario_id),
        'eh_dono': _eh_dono(request, loja),
    }

    return render(
        request,
        'AppStoreLink/InformacoesProduto.html',
        contexto
    )


def InformacoesServico(request, id_loja):
    loja = get_object_or_404(
        Loja.objects.select_related(
            'id_categoria'
        ),
        id_loja=id_loja
    )

    servicos = Servico.objects.filter(
        id_loja=loja
    ).order_by(
        'id_servico'
    )

    usuario_id = request.session.get('usuario_id')

    contexto = {
        'loja': loja,
        'servicos': servicos,
        'usuario_logado': bool(usuario_id),
        'eh_dono': _eh_dono(request, loja),
    }

    return render(
        request,
        'AppStoreLink/InformacoesServico.html',
        contexto
    )

# endregion


@require_POST
def logout_view(request):
    # flush() apaga TODOS os dados da sessão (inclusive 'usuario_id') e troca
    # a chave da sessão, então o login anterior deixa de valer.
    request.session.flush()

    messages.success(request, 'Você saiu da sua conta.')
    return redirect('index')


def tutorial(request):
    return render(request, 'AppStoreLink/tutorial.html')