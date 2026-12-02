# -*- coding: utf-8 -*-
"""
Seed do StoreLink: 2 usuários, 40 lojas (2 por categoria, por usuário),
cada loja com 2 produtos e 2 serviços. Nenhuma imagem é cadastrada.

Este script NÃO altera tabelas nem campos do banco e NÃO cria categorias nem
tipos de usuário: ele só INSERE usuários, endereços, lojas, produtos e serviços,
usando as categorias e o tipo de usuário que já existem no seu site.

Como rodar (na pasta do manage.py):

    python manage.py shell
    >>> exec(open("seed_storelink.py", encoding="utf-8").read(), globals())

Ou, de uma vez só:

    python manage.py shell < seed_storelink.py

O script pode ser rodado mais de uma vez: o que já existe (mesmo e-mail de
usuário, mesmo CNPJ de loja, mesmo nome de produto/serviço na loja) é reaproveitado.
Tudo roda dentro de uma transação: se algo falhar, nada é gravado.
"""
import re
import unicodedata
from decimal import Decimal

# Opcional: id de um TipoUsuario que JÁ EXISTE e deve ser usado nos usuários.
# Com None, o script procura um tipo que pareça "lojista"; se não houver nenhum tipo, cadastra sem tipo.
TIPO_USUARIO_ID = None

CATEGORIAS = [
    "Alimentos", "Moda", "Esportes", "Construção", "Saúde",
    "Pets", "Ambiente", "Tecnologia", "Beleza", "Outros",
]

# 40 CEPs, um por loja, na ordem em que as lojas são criadas.
CEPS = [
    "13600-001", "13600-009", "13600-010", "13600-011", "13600-015",
    "13600-020", "13600-021", "13600-030", "13600-040", "13600-042",
    "13600-050", "13600-055", "13600-060", "13600-061", "13600-069",
    "13600-070", "13600-071", "13600-073", "13600-080", "13600-081",
    "13600-082", "13600-085", "13600-090", "13600-091", "13600-092",
    "13600-095", "13600-100", "13600-110", "13600-120", "13600-130",
    "13600-140", "13600-150", "13600-160", "13600-169", "13600-170",
    "13600-180", "13600-190", "13600-191", "13600-195", "13600-200",
]

USUARIOS = [
    {
        "nome": "Rafael", "sobrenome": "Almeida",
        "cpf_base": "111444777", "telefone": "19981234567",
        "email": "rafael.almeida.storelink@gmail.com", "senha": "Rafael2026",
    },
    {
        "nome": "Camila", "sobrenome": "Ferreira",
        "cpf_base": "529982247", "telefone": "19985557788",
        "email": "camila.ferreira.storelink@outlook.com", "senha": "Camila2026",
    },
]

# Para cada categoria, 4 lojas: as 2 primeiras são do usuário 1, as 2 últimas do usuário 2.
# Loja: (nome, rua, numero, [produtos], [serviços])
# Produto/Serviço: (nome, preço, descrição)
LOJAS = {
    "Alimentos": [
        ("Padaria Pão Dourado", "Rua Sete de Setembro", "120",
         [("Pão Francês Artesanal (kg)", "18.90", "Pão francês de fermentação natural, vendido por quilo"),
          ("Bolo de Fubá com Goiabada", "24.50", "Bolo caseiro de fubá com goiabada, serve cerca de 8 fatias")],
         [("Encomenda de Salgados (cento)", "189.00", "Cento de salgados variados sob encomenda"),
          ("Café da Manhã Corporativo", "320.00", "Kit de café da manhã para até 15 pessoas, com entrega")]),
        ("Empório Sabor da Terra", "Avenida Dom Pedro I", "455",
         [("Queijo Minas Artesanal", "42.00", "Peça de queijo minas curado de aproximadamente 500 g"),
          ("Geleia de Frutas Vermelhas", "19.90", "Geleia sem conservantes em pote de 250 g")],
         [("Cesta de Presente Personalizada", "150.00", "Montagem de cesta com produtos regionais"),
          ("Degustação de Queijos e Vinhos", "220.00", "Sessão guiada de degustação para até 6 pessoas")]),
        ("Restaurante Mesa Farta", "Rua Treze de Maio", "78",
         [("Marmita Executiva de Frango", "22.00", "Arroz, feijão, frango grelhado e salada"),
          ("Feijoada Completa Individual", "34.90", "Feijoada com acompanhamentos, porção individual")],
         [("Buffet para Eventos (por pessoa)", "59.90", "Buffet completo com serviço de garçom"),
          ("Entrega Agendada de Marmitas", "12.00", "Entrega diária de marmitas para empresas, valor por entrega")]),
        ("Doceria Açúcar e Afeto", "Rua Marechal Deodoro", "310",
         [("Caixa de Brigadeiros Gourmet", "38.00", "Caixa com 12 brigadeiros de sabores variados"),
          ("Torta de Limão Inteira", "64.90", "Torta de limão com merengue, 20 cm de diâmetro")],
         [("Bolo Personalizado de Aniversário", "180.00", "Bolo decorado sob encomenda com o tema escolhido"),
          ("Mesa de Doces para Festas", "450.00", "Mesa com 100 docinhos e decoração básica")]),
    ],
    "Moda": [
        ("Boutique Estilo Urbano", "Rua Quinze de Novembro", "205",
         [("Camisa Social Slim Azul", "119.90", "Camisa de algodão com corte slim, tamanhos P ao GG"),
          ("Calça Jeans Reta Masculina", "159.90", "Jeans com elastano e lavagem escura")],
         [("Consultoria de Imagem Pessoal", "250.00", "Análise do guarda-roupa e montagem de looks"),
          ("Ajuste de Barra em Calças", "35.00", "Ajuste de barra e cintura em calças")]),
        ("Moda Bella Donna", "Avenida Padre Anchieta", "890",
         [("Vestido Midi Floral", "189.90", "Vestido de viscose estampado com manga curta"),
          ("Bolsa Transversal Média", "129.00", "Bolsa de couro sintético com alça regulável")],
         [("Personal Stylist (por hora)", "120.00", "Atendimento individual de estilo, valor por hora"),
          ("Vestido sob Medida", "480.00", "Confecção de vestido sob medida com uma prova")]),
        ("Armarinho Fio de Ouro", "Rua Coronel Paulino", "64",
         [("Kit de Linhas de Costura", "27.90", "Kit com 12 cores de linha para costura à mão e à máquina"),
          ("Tecido de Algodão Cru (metro)", "21.50", "Tecido cru liso com 1,40 m de largura, preço por metro")],
         [("Conserto de Roupas", "45.00", "Reparos de costura e troca de zíper"),
          ("Bordado Personalizado", "60.00", "Bordado de nome ou monograma em peça do cliente")]),
        ("Casual Wear Jovem", "Rua Ipiranga", "502",
         [("Camiseta Oversized Preta", "79.90", "Camiseta 100% algodão com modelagem ampla"),
          ("Jaqueta Corta-Vento Unissex", "169.90", "Jaqueta leve com capuz e bolsos laterais")],
         [("Estampa Personalizada em Camiseta", "55.00", "Aplicação da arte do cliente em camiseta"),
          ("Lavagem de Peças Delicadas", "38.00", "Lavagem e passadoria de peças delicadas")]),
    ],
    "Esportes": [
        ("Arena Sports Araras", "Rua Santos Dumont", "133",
         [("Bola de Futebol de Campo", "139.90", "Bola oficial costurada, tamanho 5"),
          ("Tênis de Corrida Amortecido", "349.90", "Tênis leve com solado de espuma e cabedal respirável")],
         [("Personalização de Camisas de Time", "75.00", "Nome e numeração em camisa de time"),
          ("Avaliação de Pisada", "90.00", "Análise da pisada com indicação de calçado")]),
        ("Pedal e Cia Bikes", "Rua Rui Barbosa", "241",
         [("Capacete de Ciclismo Adulto", "189.00", "Capacete com ajuste traseiro e viseira"),
          ("Câmara de Ar Aro 29", "24.90", "Câmara de ar com válvula presta")],
         [("Revisão Completa de Bicicleta", "160.00", "Revisão de freios, câmbio e transmissão"),
          ("Regulagem Bike Fit", "220.00", "Ajuste de selim e guidão conforme a postura do ciclista")]),
        ("Fit Life Suplementos", "Avenida Brasil", "710",
         [("Whey Protein 900 g", "129.90", "Whey protein concentrado sabor baunilha, pote de 900 g"),
          ("Luva de Treino para Academia", "49.90", "Luva com munhequeira e palma antiderrapante")],
         [("Avaliação Física Completa", "100.00", "Medidas, bioimpedância e plano inicial de treino"),
          ("Treino Personalizado Mensal", "280.00", "Planilha de treino mensal com acompanhamento")]),
        ("Quadra Mestre Esportes", "Rua Doutor Cesário Motta", "95",
         [("Raquete de Beach Tennis", "459.00", "Raquete de fibra de carbono com três camadas"),
          ("Kit com 3 Bolas de Tênis", "59.90", "Tubo com 3 bolas pressurizadas")],
         [("Aluguel de Quadra (por hora)", "90.00", "Quadra de areia com iluminação, valor por hora"),
          ("Aula Experimental de Beach Tennis", "70.00", "Aula de 1 hora com raquete emprestada")]),
    ],
    "Construção": [
        ("Casa e Obra Materiais", "Rua Joaquim Nabuco", "380",
         [("Cimento CP II 50 kg", "38.90", "Saco de cimento Portland de 50 kg"),
          ("Tinta Acrílica Branca 18 L", "289.00", "Lata de tinta acrílica fosca para paredes internas")],
         [("Entrega de Material em Obra", "60.00", "Frete para entrega no local da obra dentro da cidade"),
          ("Corte de Madeira sob Medida", "40.00", "Corte de tábuas e compensados nas medidas do cliente")]),
        ("Ferragens Pedra Forte", "Rua Tiradentes", "17",
         [("Furadeira de Impacto 650 W", "249.90", "Furadeira com maleta e jogo de brocas"),
          ("Jogo de Chaves de Fenda", "44.90", "Jogo com 6 chaves de fenda e Philips")],
         [("Afiação de Ferramentas", "25.00", "Afiação de serras, facas e alicates"),
          ("Aluguel de Betoneira (diária)", "120.00", "Betoneira de 400 litros, valor por dia")]),
        ("Depósito Tijolo Certo", "Rua José Bonifácio", "560",
         [("Tijolo Baiano (milheiro)", "890.00", "Milheiro de tijolo baiano de 8 furos"),
          ("Areia Média Lavada (m³)", "135.00", "Areia média lavada, preço por metro cúbico")],
         [("Descarga com Caminhão Munck", "250.00", "Descarga de material pesado com caminhão munck"),
          ("Cálculo de Materiais para Obra", "80.00", "Levantamento de quantidades para alvenaria")]),
        ("Eletro Luz Construções", "Rua Floriano Peixoto", "148",
         [("Fio Flexível 2,5 mm (rolo 100 m)", "219.00", "Rolo de fio flexível 2,5 mm com 100 metros"),
          ("Disjuntor Bipolar 40 A", "32.50", "Disjuntor termomagnético bipolar de 40 A")],
         [("Instalação de Chuveiro Elétrico", "110.00", "Instalação completa com fiação básica"),
          ("Laudo Elétrico Residencial", "350.00", "Vistoria e laudo da instalação elétrica da casa")]),
    ],
    "Saúde": [
        ("Farmácia Vida Plena", "Rua Amazonas", "215",
         [("Termômetro Digital Infravermelho", "89.90", "Termômetro de testa com leitura em 1 segundo"),
          ("Vitamina C Efervescente", "24.90", "Tubo com 10 comprimidos efervescentes de 1 g")],
         [("Aferição de Pressão Arterial", "10.00", "Aferição de pressão com orientação de um farmacêutico"),
          ("Aplicação de Injetáveis", "20.00", "Aplicação mediante apresentação de receita")]),
        ("Clínica Bem-Estar Saúde", "Rua Paraná", "330",
         [("Kit de Primeiros Socorros", "69.90", "Kit doméstico com curativos, gaze e antisséptico"),
          ("Máscara Descartável Tripla (50 un)", "19.90", "Caixa com 50 máscaras descartáveis de três camadas")],
         [("Consulta de Nutrição", "180.00", "Consulta com avaliação e plano alimentar"),
          ("Sessão de Fisioterapia", "130.00", "Sessão individual de 50 minutos")]),
        ("Ótica Visão Clara", "Rua Pará", "77",
         [("Armação de Acetato Feminina", "259.00", "Armação leve de acetato, modelo gatinho"),
          ("Solução para Lentes de Contato", "39.90", "Solução multiuso de 360 ml")],
         [("Exame de Vista Computadorizado", "60.00", "Exame de acuidade visual com receita"),
          ("Ajuste e Limpeza de Óculos", "15.00", "Ajuste de hastes e limpeza ultrassônica")]),
        ("Naturalis Produtos Naturais", "Rua Goiás", "412",
         [("Chá de Camomila Orgânico", "14.90", "Caixa com 20 sachês de camomila orgânica"),
          ("Óleo de Coco Extravirgem 500 ml", "36.90", "Óleo de coco prensado a frio, frasco de 500 ml")],
         [("Consultoria de Fitoterapia", "150.00", "Orientação sobre uso de plantas medicinais"),
          ("Sessão de Auriculoterapia", "90.00", "Sessão de auriculoterapia com sementes")]),
    ],
    "Pets": [
        ("Pet Shop Amigo Fiel", "Rua Bahia", "90",
         [("Ração Premium Cães Adultos 15 kg", "229.90", "Ração super premium para cães adultos de porte médio"),
          ("Coleira Peitoral Ajustável M", "54.90", "Peitoral acolchoado com regulagem, tamanho M")],
         [("Banho e Tosa Cão Pequeno", "70.00", "Banho, tosa higiênica e perfume"),
          ("Hospedagem de Pets (diária)", "85.00", "Diária com alimentação e passeios")]),
        ("Casa dos Bichos Rações", "Rua Espírito Santo", "268",
         [("Areia Higiênica para Gatos 4 kg", "27.90", "Areia de sílica sem perfume, pacote de 4 kg"),
          ("Arranhador Torre para Gatos", "189.90", "Torre com 3 níveis e esconderijo")],
         [("Tosa Higiênica", "45.00", "Tosa das áreas de higiene e unhas"),
          ("Táxi Dog", "35.00", "Transporte do pet até clínicas e pet shops da cidade")]),
        ("Aquário Mundo Azul", "Rua Minas Gerais", "156",
         [("Aquário de Vidro 60 L", "349.90", "Aquário de vidro com tampa e iluminação LED"),
          ("Ração para Peixes Tropicais", "16.90", "Ração em flocos, pote de 100 g")],
         [("Manutenção Mensal de Aquários", "140.00", "Limpeza, troca parcial de água e checagem de filtros"),
          ("Montagem de Aquário Completo", "300.00", "Montagem com substrato, decoração e ciclagem")]),
        ("Veterinária Patinhas Felizes", "Rua Alagoas", "402",
         [("Antipulgas para Cães até 10 kg", "79.90", "Comprimido mastigável com ação de 30 dias"),
          ("Shampoo Hipoalergênico Pet", "32.90", "Shampoo neutro de 300 ml para peles sensíveis")],
         [("Consulta Veterinária", "120.00", "Consulta clínica geral para cães e gatos"),
          ("Vacinação Múltipla", "95.00", "Aplicação de vacina múltipla com carteirinha")]),
    ],
    "Ambiente": [
        ("Floricultura Jardim Verde Vida", "Rua Sergipe", "134",
         [("Samambaia em Vaso 18 cm", "34.90", "Samambaia americana em vaso de 18 cm"),
          ("Orquídea Phalaenopsis", "79.90", "Orquídea adulta em vaso com cachepô")],
         [("Paisagismo Residencial", "400.00", "Projeto básico de jardim para residências"),
          ("Manutenção Mensal de Jardim", "180.00", "Poda, adubação e limpeza uma vez por mês")]),
        ("EcoLar Sustentável", "Rua Mato Grosso", "289",
         [("Composteira Doméstica", "169.90", "Composteira com 3 caixas empilháveis e torneira de chorume"),
          ("Sacola Retornável de Algodão", "12.90", "Sacola de algodão cru resistente a 10 kg")],
         [("Consultoria em Sustentabilidade", "280.00", "Diagnóstico de consumo e plano de redução de resíduos"),
          ("Captação de Água da Chuva", "650.00", "Instalação de sistema residencial de captação")]),
        ("Viveiro Mudas do Interior", "Rua Piauí", "47",
         [("Muda de Limoeiro Tahiti", "45.00", "Muda enxertada com cerca de 80 cm"),
          ("Terra Adubada 20 kg", "29.90", "Substrato orgânico pronto para plantio, saco de 20 kg")],
         [("Plantio de Árvores Frutíferas", "200.00", "Plantio e orientação inicial de cuidados"),
          ("Poda de Árvores", "150.00", "Poda de manutenção de árvores de pequeno e médio porte")]),
        ("Solar Casa Verde Energia", "Rua Ceará", "351",
         [("Luminária Solar de Jardim", "59.90", "Luminária com sensor de luz e bateria recarregável"),
          ("Painel Solar Portátil 100 W", "599.00", "Painel dobrável com saída USB e 12 V")],
         [("Projeto de Energia Solar Residencial", "500.00", "Dimensionamento e projeto para residências"),
          ("Limpeza de Painéis Solares", "220.00", "Limpeza técnica de até 10 painéis")]),
    ],
    "Tecnologia": [
        ("Tech Center Informática", "Rua Maranhão", "118",
         [("Notebook 15,6 pol. 8 GB SSD 256 GB", "2899.00", "Notebook com processador de 4 núcleos e Windows"),
          ("Mouse Sem Fio Ergonômico", "69.90", "Mouse com receptor USB e 6 botões")],
         [("Formatação e Instalação de Programas", "120.00", "Formatação com backup e instalação de programas"),
          ("Limpeza Preventiva de Computadores", "90.00", "Limpeza interna e troca de pasta térmica")]),
        ("Celular Fácil Assistência", "Rua Pernambuco", "203",
         [("Smartphone 128 GB Tela 6,5 pol.", "1299.00", "Smartphone com câmera dupla e bateria de 5000 mAh"),
          ("Carregador Turbo USB-C 25 W", "89.90", "Carregador rápido com cabo de 1 metro")],
         [("Troca de Tela de Celular", "250.00", "Substituição de tela com garantia de 90 dias"),
          ("Troca de Bateria", "130.00", "Substituição de bateria com garantia de 90 dias")]),
        ("Games e Cia", "Rua Rio Grande do Sul", "76",
         [("Controle Sem Fio para Console", "299.90", "Controle com vibração e bateria recarregável"),
          ("Headset Gamer com Microfone", "219.90", "Headset com som surround e almofadas macias")],
         [("Manutenção de Consoles", "180.00", "Limpeza, troca de pasta térmica e diagnóstico"),
          ("Montagem de PC Gamer", "250.00", "Montagem e testes das peças escolhidas pelo cliente")]),
        ("Redes e Segurança Digital", "Rua Santa Catarina", "321",
         [("Câmera de Segurança Wi-Fi Full HD", "199.90", "Câmera com visão noturna e aplicativo no celular"),
          ("Roteador Wi-Fi 6 Dual Band", "349.00", "Roteador com 4 antenas e cobertura para 150 m²")],
         [("Instalação de Câmeras (4 pontos)", "480.00", "Instalação e configuração de 4 câmeras"),
          ("Configuração de Rede Wi-Fi Empresarial", "300.00", "Planejamento e configuração de rede para pequenas empresas")]),
    ],
    "Beleza": [
        ("Studio Glamour Beleza", "Rua Paraíba", "59",
         [("Kit Shampoo e Condicionador Hidratante", "89.90", "Kit com dois frascos de 300 ml para cabelos secos"),
          ("Paleta de Sombras 12 Cores", "64.90", "Paleta com acabamento matte e cintilante")],
         [("Corte e Escova", "90.00", "Corte feminino com escova modelada"),
          ("Manicure e Pedicure", "65.00", "Manicure e pedicure com esmaltação")]),
        ("Barbearia Navalha Fina", "Rua Rio de Janeiro", "187",
         [("Pomada Modeladora Matte", "39.90", "Pomada de fixação forte e efeito fosco, 120 g"),
          ("Óleo para Barba 30 ml", "34.90", "Óleo hidratante com aroma amadeirado")],
         [("Corte Masculino", "50.00", "Corte na tesoura ou máquina com acabamento"),
          ("Barba com Toalha Quente", "40.00", "Barba completa com toalha quente e navalha")]),
        ("Espaço Pele Bonita Estética", "Rua Amapá", "142",
         [("Protetor Solar Facial FPS 50", "69.90", "Protetor facial de toque seco, 50 g"),
          ("Creme Hidratante Corporal 400 g", "44.90", "Creme com manteiga de karité e vitamina E")],
         [("Limpeza de Pele Profunda", "140.00", "Limpeza com extração, esfoliação e máscara calmante"),
          ("Massagem Relaxante", "130.00", "Sessão de 50 minutos com óleos essenciais")]),
        ("Perfumaria Essência Rara", "Rua Rondônia", "266",
         [("Perfume Feminino Floral 100 ml", "249.90", "Eau de parfum com notas de jasmim e baunilha"),
          ("Colônia Masculina Amadeirada 100 ml", "189.90", "Colônia com notas de cedro e bergamota")],
         [("Consultoria de Fragrâncias", "60.00", "Atendimento para escolher a fragrância ideal"),
          ("Embalagem Presenteável", "25.00", "Caixa de presente com laço e cartão")]),
    ],
    "Outros": [
        ("Papelaria Ponto Final", "Rua Roraima", "93",
         [("Caderno Universitário 200 Folhas", "24.90", "Caderno espiral com capa dura e 10 matérias"),
          ("Kit de Canetas Coloridas 12 Cores", "19.90", "Canetas de ponta fina para anotações")],
         [("Encadernação em Espiral", "12.00", "Encadernação de até 200 folhas"),
          ("Impressão Colorida A4 (por folha)", "3.50", "Impressão colorida em papel sulfite A4")]),
        ("Livraria Página Viva", "Rua Acre", "220",
         [("Livro de Receitas da Cozinha Brasileira", "69.90", "Livro de capa dura com 150 receitas ilustradas"),
          ("Agenda Executiva 2027", "59.90", "Agenda diária com capa flexível e marcador")],
         [("Encomenda de Livros Importados", "30.00", "Taxa de serviço por encomenda de livro importado"),
          ("Clube de Leitura Mensal", "45.00", "Assinatura mensal com encontro de discussão do livro do mês")]),
        ("Chaveiro Segurança Total", "Rua Tocantins", "174",
         [("Cadeado de Latão 40 mm", "34.90", "Cadeado com duas chaves e haste de aço"),
          ("Fechadura Externa Cromada", "119.00", "Fechadura para porta externa com 3 chaves")],
         [("Abertura de Portas e Cofres", "150.00", "Abertura sem danos, com atendimento rápido"),
          ("Cópia de Chave Simples", "12.00", "Cópia de chave comum na hora")]),
        ("Brinquedos Mundo Mágico", "Rua Distrito Federal", "308",
         [("Quebra-Cabeça 500 Peças", "49.90", "Quebra-cabeça com paisagem em caixa rígida"),
          ("Carrinho de Controle Remoto", "129.90", "Carrinho com bateria recarregável e alcance de 30 m")],
         [("Embalagem para Presente", "8.00", "Embrulho de presente com papel e laço"),
          ("Montagem de Kit Festa", "160.00", "Kit com brinquedos e lembrancinhas para 10 crianças")]),
    ],
}

PROVEDORES = ["gmail", "hotmail", "outlook", "yahoo", "ymail"]

# Mesmos padrões usados na views.py
PADRAO_EMAIL = r'^[a-zA-Z0-9_.+-]+@(gmail|hotmail|outlook|yahoo|ymail)\.com$'
PADRAO_SENHA = r'^(?=.*[a-z])(?=.*[A-Z])(?=.*\d).{8,}'


def gerar_cpf(base9):
    nums = [int(c) for c in base9]
    for peso_inicial in (10, 11):
        soma = sum(n * (peso_inicial - i) for i, n in enumerate(nums))
        dv = (soma * 10) % 11
        nums.append(0 if dv == 10 else dv)
    return "".join(map(str, nums))


def gerar_cnpj(base12):
    nums = [int(c) for c in base12]
    for pesos in ([5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2],
                  [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]):
        resto = sum(n * p for n, p in zip(nums, pesos)) % 11
        nums.append(0 if resto < 2 else 11 - resto)
    return "".join(map(str, nums))


def slug(texto):
    sem_acento = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return ".".join(re.findall(r"[a-z0-9]+", sem_acento.lower()))


def montar_dados():
    """Monta todos os dados (sem tocar no banco)."""
    usuarios = []
    for u in USUARIOS:
        usuarios.append({
            "nome": u["nome"], "sobrenome": u["sobrenome"],
            "cpf": gerar_cpf(u["cpf_base"]), "telefone": u["telefone"],
            "email": u["email"], "senha": u["senha"],
        })

    lojas = []
    idx = 0
    for categoria in CATEGORIAS:
        for pos, (nome, rua, numero, produtos, servicos) in enumerate(LOJAS[categoria]):
            raiz_cnpj = 20000000 + (idx + 1) * 1234567          # 8 dígitos
            lojas.append({
                "indice": idx + 1,
                "dono": 0 if pos < 2 else 1,
                "categoria": categoria,
                "nome": nome,
                "rua": rua,
                "numero": numero,
                "cep": CEPS[idx].replace("-", ""),
                "email": f"contato.{slug(nome)}@{PROVEDORES[idx % 5]}.com",
                "telefone": f"199{30000000 + (idx + 1) * 1234567:08d}",
                "cnpj": gerar_cnpj(f"{raiz_cnpj:08d}0001"),
                "produtos": [{"nome": n, "preco": Decimal(p), "descricao": d} for n, p, d in produtos],
                "servicos": [{"nome": n, "preco": Decimal(p), "descricao": d} for n, p, d in servicos],
            })
            idx += 1
    return {"usuarios": usuarios, "lojas": lojas}


def validar(dados):
    """Confere os dados com as mesmas regras da views.py antes de gravar."""
    erros = []
    usuarios, lojas = dados["usuarios"], dados["lojas"]

    for u in usuarios:
        if not re.match(PADRAO_EMAIL, u["email"]):
            erros.append(f"E-mail de usuário inválido: {u['email']}")
        if not re.match(PADRAO_SENHA, u["senha"]):
            erros.append(f"Senha fraca para {u['nome']}")
        if not re.match(r"^\d{11}$", u["cpf"]):
            erros.append(f"CPF inválido: {u['cpf']}")

    if len(lojas) != 40:
        erros.append(f"Esperadas 40 lojas, geradas {len(lojas)}")

    for campo in ("email", "telefone", "cnpj", "cep", "nome"):
        valores = [l[campo] for l in lojas]
        if len(set(valores)) != len(valores):
            erros.append(f"Valores repetidos em lojas: {campo}")

    for l in lojas:
        if not re.match(PADRAO_EMAIL, l["email"]):
            erros.append(f"E-mail de loja inválido: {l['email']}")
        if not re.match(r"^.{14,14}$", l["cnpj"]):
            erros.append(f"CNPJ inválido: {l['cnpj']}")
        if not re.match(r"^.{11,11}$", l["telefone"]):
            erros.append(f"Telefone inválido: {l['telefone']}")
        if not re.match(r"^\d{8}$", l["cep"]):
            erros.append(f"CEP inválido: {l['cep']}")
        if len(l["produtos"]) != 2 or len(l["servicos"]) != 2:
            erros.append(f"{l['nome']} precisa ter 2 produtos e 2 serviços")
        for item in l["produtos"] + l["servicos"]:
            if not item["nome"] or len(item["nome"]) > 100:
                erros.append(f"Nome inválido em {l['nome']}: {item['nome']}")
            if item["preco"] <= 0:
                erros.append(f"Preço inválido em {l['nome']}: {item['nome']}")

    for categoria in CATEGORIAS:
        for dono in (0, 1):
            qtd = sum(1 for l in lojas if l["categoria"] == categoria and l["dono"] == dono)
            if qtd < 2:
                erros.append(f"Usuário {dono + 1} tem {qtd} loja(s) em {categoria}")

    if erros:
        raise ValueError("Dados inválidos:\n- " + "\n- ".join(erros))


def escolher_tipo_usuario(TipoUsuario):
    """Só LÊ o que já existe no banco. Nunca cria tipo de usuário."""
    if TIPO_USUARIO_ID is not None:
        return TipoUsuario.objects.get(pk=TIPO_USUARIO_ID)

    tipos = list(TipoUsuario.objects.all())
    if not tipos:
        print("Aviso: não há nenhum tipo de usuário no banco; os usuários serão cadastrados sem tipo.")
        return None

    for tipo in tipos:
        texto = " ".join(str(getattr(tipo, f.name)) for f in tipo._meta.concrete_fields).lower()
        if any(p in texto for p in ("loj", "vend", "comerc", "propriet")):
            return tipo

    print("Aviso: nenhum tipo de usuário parece 'lojista'. Usando o primeiro:", tipos[0])
    print("       Tipos existentes:", [str(t) for t in tipos], "(ajuste TIPO_USUARIO_ID se precisar)")
    return tipos[0]


def seed():
    from django.contrib.auth.hashers import make_password
    from django.db import transaction
    from AppStoreLink.models import Usuario, Loja, Endereco, Produto, Servico, TipoUsuario, Categoria

    dados = montar_dados()
    validar(dados)
    tipo_usuario = escolher_tipo_usuario(TipoUsuario)

    novos = {"usuarios": 0, "lojas": 0, "produtos": 0, "servicos": 0}

    # As categorias só são LIDAS (nunca criadas). Se faltar alguma, o script para antes de gravar qualquer coisa.
    categorias = {}
    faltando = []
    for nome in CATEGORIAS:
        categoria = Categoria.objects.filter(tipo_categoria=nome).first()
        if categoria is None:
            faltando.append(nome)
        else:
            categorias[nome] = categoria
    if faltando:
        raise RuntimeError(
            "Categorias não encontradas no banco: " + ", ".join(faltando)
            + ". Nada foi cadastrado. Categorias existentes: "
            + str(list(Categoria.objects.values_list("tipo_categoria", flat=True)))
        )

    with transaction.atomic():
        donos = []
        for u in dados["usuarios"]:
            usuario = Usuario.objects.filter(email=u["email"]).first()
            if usuario is None:
                usuario = Usuario.objects.create(
                    nome=u["nome"],
                    sobrenome=u["sobrenome"],
                    email=u["email"],
                    senha=make_password(u["senha"]),
                    telefone=u["telefone"],
                    cpf=u["cpf"],
                    id_tipo_usuario=tipo_usuario,
                )
                novos["usuarios"] += 1
            donos.append(usuario)

        for l in dados["lojas"]:
            loja = Loja.objects.filter(cnpj=l["cnpj"]).first()
            if loja is None:
                endereco = Endereco.objects.create(
                    rua=l["rua"],
                    numero_estabelecimento=l["numero"],
                    cep=l["cep"],
                )
                loja = Loja.objects.create(
                    nome_loja=l["nome"],
                    id_endereco=endereco,
                    id_categoria=categorias[l["categoria"]],
                    id_dono=donos[l["dono"]],
                    email_loja=l["email"],
                    telefone_loja=l["telefone"],
                    cnpj=l["cnpj"],
                    link="",
                )
                novos["lojas"] += 1

            for p in l["produtos"]:
                if not Produto.objects.filter(id_loja=loja, nome_produto=p["nome"]).exists():
                    Produto.objects.create(
                        nome_produto=p["nome"],
                        preco=p["preco"],
                        descricao=p["descricao"],
                        id_loja=loja,
                        id_categoria=categorias[l["categoria"]],
                    )
                    novos["produtos"] += 1

            for s in l["servicos"]:
                if not Servico.objects.filter(id_loja=loja, nome_servico=s["nome"]).exists():
                    Servico.objects.create(
                        nome_servico=s["nome"],
                        preco=s["preco"],
                        descricao=s["descricao"],
                        id_loja=loja,
                    )
                    novos["servicos"] += 1

    print("Cadastro concluído!")
    print(f"  Usuários criados:  {novos['usuarios']}")
    print(f"  Lojas criadas:     {novos['lojas']}")
    print(f"  Produtos criados:  {novos['produtos']}")
    print(f"  Serviços criados:  {novos['servicos']}")
    print("Logins para teste:")
    for u in dados["usuarios"]:
        print(f"  {u['email']}  /  {u['senha']}")


seed()