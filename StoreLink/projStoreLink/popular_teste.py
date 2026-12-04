import os
import django
from decimal import Decimal

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "projStoreLink.settings")
django.setup()

from django.contrib.auth.hashers import make_password
from django.db import transaction
from AppStoreLink.models import (
    Categoria, Endereco, Usuario, Loja, Produto, Servico, LojaFavoritas, Avaliacao
)

CATEGORIAS = [
    "Alimentos", "Moda", "Esportes", "Construção", "Saúde",
    "Pets", "Ambiente", "Tecnologia", "Beleza", "Outros",
]

LOJAS_TESTE = [
    ("Alimentos",  "Sabor & Cia",          "Avenida Dona Renata",      "120", "13600001", "19991110001", "11111111000101", "Hambúrguer Artesanal", "29.90", "Entrega de Kits Festa", "180.00"),
    ("Moda",       "Estilo Urbano",        "Rua Tiradentes",           "245", "13600010", "19991110002", "22222222000102", "Jaqueta Jeans Premium", "179.90", "Ajuste de Roupas", "40.00"),
    ("Esportes",   "FitZone Araras",       "Rua Júlio Mesquita",       "310", "13600020", "19991110003", "33333333000103", "Par de Halteres 10kg", "149.90", "Avaliação Física", "90.00"),
    ("Construção", "Casa & Obra",          "Avenida Zurita",           "512", "13600030", "19991110004", "44444444000104", "Furadeira de Impacto", "259.00", "Entrega em Obra", "60.00"),
    ("Saúde",      "Farmácia Vida Plena",  "Rua Nunes Machado",        "88",  "13600040", "19991110005", "55555555000105", "Termômetro Digital", "79.90", "Aferição de Pressão", "15.00"),
    ("Pets",       "Pet Vida",             "Rua Coronel André Ulson",  "190", "13600050", "19991110006", "66666666000106", "Ração Premium 15kg", "219.90", "Banho e Tosa", "75.00"),
    ("Ambiente",   "Jardim Verde",         "Avenida Loreto",           "405", "13600060", "19991110007", "77777777000107", "Orquídea Phalaenopsis", "69.90", "Paisagismo Residencial", "350.00"),
    ("Tecnologia", "Tech Center Araras",   "Rua América",              "154", "13600070", "19991110008", "88888888000108", "Mouse Sem Fio Pro", "89.90", "Formatação de Notebook", "120.00"),
    ("Beleza",     "Bella Store",          "Rua Albino Cardoso",       "72",  "13600080", "19991110009", "99999999000109", "Kit Skincare Completo", "139.90", "Limpeza de Pele", "140.00"),
    ("Outros",     "Papelaria Ponto Final","Rua Barão de Arary",       "301", "13600090", "19991110010", "10101010000110", "Caderno Universitário", "28.90", "Encadernação Espiral", "12.00"),
]

with transaction.atomic():
    # 1. Garante as 10 categorias no banco
    cats = {}
    for nome_cat in CATEGORIAS:
        cat, _ = Categoria.objects.get_or_create(tipo_categoria=nome_cat)
        cats[nome_cat] = cat

    # 2. Cria usuário de teste
    usuario, _ = Usuario.objects.get_or_create(
        email="teste.storelink@gmail.com",
        defaults={
            "nome": "Usuário",
            "sobrenome": "Teste",
            "senha": make_password("Teste2026"),
            "telefone": "19999990000",
            "cpf": "12345678909",
        },
    )

    # 3. Cria 1 loja por categoria + produto + serviço + avaliação
    lojas_criadas = []
    for i, (cat_nome, nome, rua, num, cep, tel, cnpj, prod_nome, prod_preco, serv_nome, serv_preco) in enumerate(LOJAS_TESTE):
        loja = Loja.objects.filter(cnpj=cnpj).first()
        if not loja:
            end = Endereco.objects.create(rua=rua, numero_estabelecimento=num, cep=cep)
            loja = Loja.objects.create(
                nome_loja=nome,
                telefone_loja=tel,
                email_loja=f"loja{i+1}@gmail.com",
                cnpj=cnpj,
                link="https://storelink.com.br",
                id_endereco=end,
                id_categoria=cats[cat_nome],
                id_dono=usuario,
            )

        Produto.objects.get_or_create(
            id_loja=loja,
            nome_produto=prod_nome,
            defaults={
                "preco": Decimal(prod_preco),
                "descricao": f"{prod_nome} disponível na {nome}.",
                "id_categoria": cats[cat_nome],
            },
        )

        Servico.objects.get_or_create(
            id_loja=loja,
            nome_servico=serv_nome,
            defaults={
                "preco": Decimal(serv_preco),
                "descricao": f"Serviço de {serv_nome.lower()} oferecido pela {nome}.",
            },
        )

        if not Avaliacao.objects.filter(id_usuario=usuario, id_loja=loja).exists():
            Avaliacao.objects.create(
                nota=5,
                comentario=f"Ótimo atendimento na {nome}!",
                id_usuario=usuario,
                id_loja=loja,
            )

        lojas_criadas.append(loja)

    # 4. Favorita as 3 primeiras lojas para testar a tela inicial e Minha conta
    for loja in lojas_criadas[:3]:
        LojaFavoritas.objects.get_or_create(id_usuario=usuario, id_loja=loja)

print("Pronto! 10 lojas criadas (1 por categoria) com produtos, serviços e 3 favoritas.")
print("Login de teste: teste.storelink@gmail.com | Senha: Teste2026")