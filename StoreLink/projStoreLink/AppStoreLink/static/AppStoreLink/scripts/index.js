//#region TEMA
// Cuida do modo claro/escuro em todas as páginas com persistência em localStorage.
function atualizarBotaoTema(botao) {
  const botoes = botao ? [botao] : Array.from(document.querySelectorAll('.theme-toggle'));
  if (!botoes.length) return;
  const escuro = document.body.classList.contains('dark');
  botoes.forEach(item => {
    item.innerHTML = escuro
      ? '<span class="sl-icon sl-sun" aria-hidden="true"></span><span class="theme-label">Modo claro</span>'
      : '<span class="sl-icon sl-moon" aria-hidden="true"></span><span class="theme-label">Modo escuro</span>';
    item.setAttribute('aria-pressed', escuro ? 'true' : 'false');
    item.setAttribute('title', escuro ? 'Ativar modo claro' : 'Ativar modo escuro');
  });
}

function aplicarTema(escuro) {
  document.documentElement.classList.toggle('dark', escuro);
  if (document.body) {
    document.body.classList.toggle('dark', escuro);
  }
}

function toggleTheme(botao) {
  const escuro = !document.body.classList.contains('dark');
  aplicarTema(escuro);
  localStorage.setItem('theme', escuro ? 'dark' : 'light');
  atualizarBotaoTema();
}

function iniciarTema() {
  const salvo = localStorage.getItem('theme');
  const escuro = salvo === 'dark';
  aplicarTema(escuro);
  atualizarBotaoTema();
}

// Aplica imediatamente o tema salvo para evitar flash claro ao navegar.
(function () {
  try {
    if (localStorage.getItem('theme') === 'dark') {
      document.documentElement.classList.add('dark');
    }
  } catch (_) {}
})();
//#endregion

//#region MENU RESPONSIVO E SIDEBAR MOBILE
function fecharMenusMobile() {
  document.querySelector('.sidebar')?.classList.remove('open');
  document.querySelector('.sidebar-backdrop')?.classList.remove('open');
  document.querySelector('.topbar')?.classList.remove('menu-open');
}

function iniciarMenuResponsivo() {
  const topbar = document.querySelector('.topbar');
  const sidebar = document.querySelector('.sidebar');

  // Garante backdrop para a sidebar em telas menores
  let backdrop = document.querySelector('.sidebar-backdrop');
  if (sidebar && !backdrop) {
    backdrop = document.createElement('div');
    backdrop.className = 'sidebar-backdrop';
    document.body.appendChild(backdrop);
  }

  backdrop?.addEventListener('click', fecharMenusMobile);

  document.addEventListener('keydown', evento => {
    if (evento.key === 'Escape') fecharMenusMobile();
  });

  if (topbar) {
    topbar.addEventListener('click', evento => {
      const alvo = evento.target;
      if (!(alvo instanceof Element)) return;

      if (alvo.closest('.mobile-menu-btn')) {
        topbar.classList.toggle('menu-open');
        return;
      }

      if (alvo.closest('.mobile-cat-btn') && sidebar) {
        const abrir = !sidebar.classList.contains('open');
        sidebar.classList.toggle('open', abrir);
        backdrop?.classList.toggle('open', abrir);
      }
    });
  }

  sidebar?.addEventListener('click', evento => {
    const alvo = evento.target;
    if (!(alvo instanceof Element)) return;
    if (alvo.closest('.sidebar-close-btn') || alvo.closest('.cat-btn')) {
      fecharMenusMobile();
    }
  });
}
//#endregion

//#region NAVEGAÇÃO
// Centraliza os botões que navegam usando data-url.
function setActiveNav(botao) {
  if (!botao) return;
  document.querySelectorAll('.nav-btn').forEach(item => item.classList.remove('active'));
  botao.classList.add('active');
}

function navegar(elemento) {
  if (elemento?.dataset.url) window.location.href = elemento.dataset.url;
}
//#endregion

//#region IMAGENS
// Faz o preview das imagens selecionadas sem repetir o mesmo código em cada tela.
function prepararPreviewImagem(input, preview, area) {
  if (!input || !preview || !area || input.dataset.previewPreparado) return;
  input.dataset.previewPreparado = '1';

  if (preview.getAttribute('src')) area.classList.add('tem-imagem');

  area.querySelectorAll('[class*="botao-imagem"], [class*="trocar-imagem"]').forEach(botao => {
    botao.addEventListener('click', () => input.click());
  });

  input.addEventListener('change', function () {
    const arquivo = this.files?.[0];
    if (!arquivo) return;

    if (!arquivo.type.startsWith('image/')) {
      alert('Selecione um arquivo de imagem.');
      this.value = '';
      return;
    }

    const url = URL.createObjectURL(arquivo);
    preview.src = url;
    area.classList.add('tem-imagem');
    preview.onload = () => URL.revokeObjectURL(url);
  });
}

function iniciarImagens() {
  document.querySelectorAll('.produto-imagem').forEach(area => {
    prepararPreviewImagem(area.querySelector('.produto-imagem-input'), area.querySelector('.produto-preview'), area);
  });

  document.querySelectorAll('.servico-imagem').forEach(area => {
    prepararPreviewImagem(area.querySelector('.servico-imagem-input'), area.querySelector('.servico-preview'), area);
  });

  prepararPreviewImagem(
    document.getElementById('foto-consumidor'),
    document.getElementById('preview-consumidor'),
    document.querySelector('.consumidor-avatar')
  );

  prepararPreviewImagem(
    document.getElementById('foto-estabelecimento'),
    document.getElementById('preview-estabelecimento'),
    document.querySelector('.perfil-cover')
  );
}

// Substitui os antigos onerror dos HTMLs.
function tratarErroImagem(imagem) {
  imagem.classList.add('imagem-falhou');
  const fallback = imagem.nextElementSibling;
  if (fallback?.matches('.info-sem-imagem, .tutorial-sem-print')) {
    fallback.classList.add('imagem-fallback-visivel');
  }
}
//#endregion

//#region PERFIL DO CONSUMIDOR
// Libera nome e sobrenome só quando o usuário clica em editar.
function editarConsumidor(botao) {
  const form = document.getElementById('formEditarConsumidor');
  if (!form) return;

  const editando = !form.classList.contains('editando');
  form.classList.toggle('editando', editando);
  form.querySelectorAll('input[name="nome"], input[name="sobrenome"]').forEach(campo => campo.readOnly = !editando);

  const salvar = form.querySelector('.consumidor-salvar-alteracoes');
  if (salvar) salvar.hidden = !editando;

  if (editando) {
    botao.innerHTML = '<span class="sl-icon sl-x" aria-hidden="true"></span> Cancelar edição';
    form.querySelector('input[name="nome"]')?.focus();
  } else {
    botao.innerHTML = '<span class="sl-icon sl-pencil" aria-hidden="true"></span> Editar usuário';
    form.reset();
  }
}
//#endregion

//#region PERFIL DA LOJA
// Monta o dropdown de classificação usando as mesmas cores da sidebar.
const classesCategorias = {
  'Alimentos': 'cat-alimentos',
  'Moda': 'cat-moda',
  'Esportes': 'cat-esportes',
  'Construção': 'cat-construcao',
  'Saúde': 'cat-saude',
  'Pets': 'cat-pets',
  'Ambiente': 'cat-ambiente',
  'Tecnologia': 'cat-tecnologia',
  'Beleza': 'cat-beleza',
  'Outros': 'cat-outros'
};

const classesClassificacao = {
  'Alimentos': 'classificacao-alimentos',
  'Moda': 'classificacao-moda',
  'Esportes': 'classificacao-esportes',
  'Construção': 'classificacao-construcao',
  'Saúde': 'classificacao-saude',
  'Pets': 'classificacao-pets',
  'Ambiente': 'classificacao-ambiente',
  'Tecnologia': 'classificacao-tecnologia',
  'Beleza': 'classificacao-beleza',
  'Outros': 'classificacao-outros'
};

function aplicarClassificacao(nome, valor = nome) {
  const texto = document.getElementById('classifName');
  const input = document.getElementById('categoria-input');
  if (!texto || !input) return;

  texto.textContent = nome;
  input.value = valor;

  Object.values(classesClassificacao).forEach(classe => document.body.classList.remove(classe));
  document.body.classList.add(classesClassificacao[valor] || classesClassificacao.Outros);
}

function iniciarClassificacaoLoja() {
  const botao = document.getElementById('classifBtn');
  const dropdown = document.getElementById('classifDropdown');
  const input = document.getElementById('categoria-input');
  if (!botao || !dropdown || !input || dropdown.dataset.preparado) return;
  dropdown.dataset.preparado = '1';

  Object.keys(classesCategorias).forEach(nome => {
    const opcao = document.createElement('button');
    opcao.type = 'button';
    opcao.className = `perfil-classif-option ${classesCategorias[nome]}`;
    opcao.textContent = nome;
    opcao.addEventListener('click', evento => {
      evento.stopPropagation();

      if (nome === 'Outros') {
        const personalizado = prompt('Digite o nome da classificação da loja:');
        if (personalizado?.trim()) aplicarClassificacao(personalizado.trim(), nome);
      } else {
        aplicarClassificacao(nome, nome);
      }

      dropdown.classList.remove('open');
    });
    dropdown.appendChild(opcao);
  });

  aplicarClassificacao(input.value.trim() || 'Alimentos', input.value.trim() || 'Alimentos');

  botao.addEventListener('click', evento => {
    evento.stopPropagation();
    dropdown.classList.toggle('open');
  });

  document.addEventListener('click', () => dropdown.classList.remove('open'));
}

// Consulta o CEP e preenche a rua, igual ao código que antes ficava no HTML.
function iniciarCep() {
  const campoCep = document.querySelector('[name="cep"]');
  if (!campoCep || campoCep.dataset.cepPreparado) return;
  campoCep.dataset.cepPreparado = '1';

  campoCep.addEventListener('blur', async () => {
    const cep = campoCep.value.replace(/\D/g, '');
    if (cep.length !== 8) return;

    try {
      const resposta = await fetch(`/api/cep/${cep}/`);
      const dados = await resposta.json();

      if (!resposta.ok) {
        alert(dados.erro);
        return;
      }

      const rua = document.querySelector('[name="rua"]');
      if (rua && dados.rua) rua.value = dados.rua;

      const proximo = document.querySelector(dados.rua ? '[name="numero"]' : '[name="rua"]');
      proximo?.focus();
    } catch (_) {
      alert('Não foi possível consultar o CEP agora.');
    }
  });
}
//#endregion

//#region PRODUTOS
// A cor do card já vem do CSS da categoria da loja; aqui só cuidamos dos estados do formulário.
function atualizarCategoriaProduto(select) {
  const card = select?.closest('.produto-card-novo');
  if (!card) return;

  const categoria = select.options[select.selectedIndex]?.dataset.categoria || '';
  const texto = card.querySelector('.produto-categoria-selecionada');
  card.classList.toggle('tem-categoria', !!categoria);
  if (categoria) card.dataset.categoria = categoria;
  else card.removeAttribute('data-categoria');

  Object.values(classesCategorias).forEach(cls => select.classList.remove(cls));
  if (categoria && classesCategorias[categoria]) {
    select.classList.add(classesCategorias[categoria]);
  }
  if (texto) texto.textContent = categoria || 'Nenhuma categoria selecionada';
}

function adicionarProduto() {
  const novo = document.getElementById('produtoCardNovo');
  const criar = document.getElementById('produtoCriarCard');
  if (!novo || !criar) return;

  novo.classList.add('aberto');
  criar.classList.add('oculto');
  novo.scrollIntoView({ behavior: 'smooth', inline: 'center', block: 'nearest' });
  novo.querySelector('input[name="nome_produto"]')?.focus();
}

function cancelarNovoProduto() {
  const novo = document.getElementById('produtoCardNovo');
  const criar = document.getElementById('produtoCriarCard');
  const form = document.getElementById('formNovoProduto');
  if (!novo || !criar || !form) return;

  form.reset();
  const imagem = novo.querySelector('.produto-imagem');
  const preview = imagem?.querySelector('.produto-preview');
  imagem?.classList.remove('tem-imagem');
  preview?.removeAttribute('src');
  novo.classList.remove('tem-categoria', 'aberto');

  const categoria = novo.querySelector('.produto-categoria-selecionada');
  if (categoria) categoria.textContent = 'Nenhuma categoria selecionada';
  criar.classList.remove('oculto');
}

function editarProduto(botao) {
  const card = botao?.closest('.produto-card-salvo');
  if (!card) return;

  const editando = !card.classList.contains('editando');
  card.classList.toggle('editando', editando);
  card.querySelectorAll('.produto-form-salvo input, .produto-form-salvo textarea').forEach(campo => campo.readOnly = !editando);

  const salvar = card.querySelector('.produto-salvar-alteracoes');
  if (salvar) salvar.hidden = !editando;
  if (editando) card.querySelector('input[name="nome_produto"]')?.focus();
}
//#endregion

//#region SERVIÇOS
// Mesma lógica dos produtos, mas aplicada aos cards de serviço.
function atualizarCategoriaServico(select) {
  const card = select?.closest('.servico-card-novo');
  if (!card) return;

  const categoria = select.options[select.selectedIndex]?.dataset.categoria || '';
  const texto = card.querySelector('.servico-categoria-selecionada');
  card.classList.toggle('tem-categoria', !!categoria);
  if (texto) texto.textContent = categoria || 'Nenhuma categoria selecionada';
}

function adicionarServico() {
  const novo = document.getElementById('servicoCardNovo');
  const criar = document.getElementById('servicoCriarCard');
  if (!novo || !criar) return;

  novo.classList.add('aberto');
  criar.classList.add('oculto');
  novo.scrollIntoView({ behavior: 'smooth', inline: 'center', block: 'nearest' });
  novo.querySelector('input[name="nome_servico"]')?.focus();
}

function cancelarNovoServico() {
  const novo = document.getElementById('servicoCardNovo');
  const criar = document.getElementById('servicoCriarCard');
  const form = document.getElementById('formNovoServico');
  if (!novo || !criar || !form) return;

  form.reset();
  const imagem = novo.querySelector('.servico-imagem');
  const preview = imagem?.querySelector('.servico-preview');
  imagem?.classList.remove('tem-imagem');
  preview?.removeAttribute('src');
  novo.classList.remove('tem-categoria', 'aberto');

  const categoria = novo.querySelector('.servico-categoria-selecionada');
  if (categoria) categoria.textContent = 'Nenhuma categoria selecionada';
  criar.classList.remove('oculto');
}

function editarServico(botao) {
  const card = botao?.closest('.servico-card-salvo');
  if (!card) return;

  const editando = !card.classList.contains('editando');
  card.classList.toggle('editando', editando);
  card.querySelectorAll('.servico-form-salvo input, .servico-form-salvo textarea').forEach(campo => campo.readOnly = !editando);

  const salvar = card.querySelector('.servico-salvar-alteracoes');
  if (salvar) salvar.hidden = !editando;
  if (editando) card.querySelector('input[name="nome_servico"]')?.focus();
}
//#endregion

//#region INFORMAÇÕES DA LOJA
// Abre e fecha a edição dos comentários e dos dados da loja.
function abrirEdicao(botao) {
  botao?.closest('.info-comentario-card')?.classList.add('editando');
}

function fecharEdicao(botao) {
  botao?.closest('.info-comentario-card')?.classList.remove('editando');
}

function abrirEdicaoLoja(botao) {
  const card = botao?.closest('.info-loja-card');
  if (!card) return;

  const valor = (seletor, fallback = '') => card.querySelector(seletor)?.textContent.trim() ?? fallback;
  const preencher = (seletor, dado) => {
    const campo = card.querySelector(seletor);
    if (campo) campo.value = dado;
  };

  preencher('.js-editar-loja-nome', valor('.js-loja-nome'));
  preencher('.js-editar-loja-rua', valor('.js-loja-rua'));
  preencher('.js-editar-loja-numero', valor('.js-loja-numero'));
  preencher('.js-editar-loja-cep', formatarCep(valor('.js-loja-cep')));
  preencher('.js-editar-loja-email', valor('.js-loja-email'));

  const telefone = valor('.js-loja-telefone');
  preencher('.js-editar-loja-telefone', telefone === 'Não informado' ? '' : formatarTelefone(telefone));
  preencher('.js-editar-loja-cnpj', formatarCnpj(valor('.js-loja-cnpj')));

  const linkElemento = card.querySelector('.js-loja-link');
  const link = linkElemento ? (linkElemento.dataset.link || linkElemento.textContent.trim()) : '';
  preencher('.js-editar-loja-link', link === 'Não possui' ? '' : link);
  preencher('.js-editar-loja-categoria', valor('.js-loja-categoria'));
  card.classList.add('editando');
}

function cancelarEdicaoLoja(botao) {
  botao?.closest('.info-loja-card')?.classList.remove('editando');
}
//#endregion

//#region INFORMAÇÕES DE PRODUTO E SERVIÇO
// Preenche o formulário de edição com o que já está aparecendo no card.
function abrirEdicaoItem(botao, tipo) {
  const card = botao?.closest(`.info-${tipo}-card`);
  if (!card) return;

  const nome = card.querySelector('.js-nome');
  const preco = card.querySelector('.js-preco');
  const descricao = card.querySelector('.js-descricao');
  const inputNome = card.querySelector('.js-editar-nome');
  const inputPreco = card.querySelector('.js-editar-preco');
  const inputDescricao = card.querySelector('.js-editar-descricao');
  if (!nome || !preco || !descricao || !inputNome || !inputPreco || !inputDescricao) return;

  inputNome.value = nome.textContent.trim();
  inputPreco.value = formatarMoedaValorInicial(preco.textContent);
  const atual = descricao.textContent.trim();
  inputDescricao.value = atual === 'Sem descrição.' ? '' : atual;
  card.classList.add('editando');
}

function abrirEdicaoProduto(botao) {
  abrirEdicaoItem(botao, 'produto');
}

function abrirEdicaoServico(botao) {
  abrirEdicaoItem(botao, 'servico');
}

function cancelarEdicaoProduto(botao) {
  botao?.closest('.info-produto-card')?.classList.remove('editando');
}

function cancelarEdicaoServico(botao) {
  botao?.closest('.info-servico-card')?.classList.remove('editando');
}
//#endregion

//#region FAVORITOS
// Busca os favoritos do usuário e deixa cada coração no estado certo.
function pegarIdLojaFavorito(form) {
  const resultado = form?.getAttribute('action')?.match(/\/loja\/(\d+)\/favoritar\/?/);
  return resultado?.[1] || null;
}

function atualizarCoracoesFavoritos(lojasFavoritas) {
  document.querySelectorAll('form[action*="/favoritar/"]').forEach(form => {
    const idLoja = pegarIdLojaFavorito(form);
    const botao = form.querySelector('.loja-card-fav, .resultado-card-fav, .info-favoritar');
    if (!idLoja || !botao) return;

    const ativo = lojasFavoritas.includes(idLoja);
    botao.innerHTML = ativo
      ? '<span class="sl-icon sl-heart-fill" aria-hidden="true"></span>'
      : '<span class="sl-icon sl-heart" aria-hidden="true"></span>';
    botao.setAttribute('aria-label', ativo ? 'Remover dos favoritos' : 'Favoritar loja');
    botao.setAttribute('title', ativo ? 'Remover dos favoritos' : 'Favoritar loja');
  });
}

async function carregarFavoritos() {
  if (!document.querySelector('form[action*="/favoritar/"]')) return;

  try {
    const resposta = await fetch('/perfil-consumidor/', {
      method: 'GET',
      credentials: 'same-origin',
      cache: 'no-store'
    });

    if (!resposta.ok) return;

    const documento = new DOMParser().parseFromString(await resposta.text(), 'text/html');
    const favoritos = [];

    documento.querySelectorAll('form[action*="/favoritar/"]').forEach(form => {
      const id = pegarIdLojaFavorito(form);
      if (id && !favoritos.includes(id)) favoritos.push(id);
    });

    atualizarCoracoesFavoritos(favoritos);
  } catch (_) {
    // Se não der para consultar, o coração fica no estado que veio do HTML.
  }
}
//#endregion

//#region EVENTOS
// Um único lugar cuida dos cliques que antes estavam espalhados como onclick nos HTMLs.
function iniciarEventos() {
  document.addEventListener('click', evento => {
    const alvo = evento.target;
    if (!(alvo instanceof Element)) return;

    const tema = alvo.closest('.theme-toggle');
    if (tema) {
      toggleTheme(tema);
      return;
    }

    const editarConsumidorBtn = alvo.closest('.consumidor-editar-btn');
    if (editarConsumidorBtn) {
      editarConsumidor(editarConsumidorBtn);
      return;
    }

    const editarLoja = alvo.closest('.info-editar-loja');
    if (editarLoja) {
      abrirEdicaoLoja(editarLoja);
      return;
    }

    const cancelarLoja = alvo.closest('.info-loja-cancelar');
    if (cancelarLoja) {
      cancelarEdicaoLoja(cancelarLoja);
      return;
    }

    const editarComentario = alvo.closest('.info-comentario-editar');
    if (editarComentario) {
      abrirEdicao(editarComentario);
      return;
    }

    const editarItem = alvo.closest('.info-item-editar');
    if (editarItem) {
      if (editarItem.closest('.info-produto-card')) abrirEdicaoProduto(editarItem);
      else if (editarItem.closest('.info-servico-card')) abrirEdicaoServico(editarItem);
      return;
    }

    const cancelarEdicao = alvo.closest('.info-edicao-cancelar');
    if (cancelarEdicao) {
      if (cancelarEdicao.closest('.info-produto-card')) cancelarEdicaoProduto(cancelarEdicao);
      else if (cancelarEdicao.closest('.info-servico-card')) cancelarEdicaoServico(cancelarEdicao);
      else if (cancelarEdicao.closest('.info-comentario-card')) fecharEdicao(cancelarEdicao);
      return;
    }

    const editarProdutoBtn = alvo.closest('.produto-editar-info');
    if (editarProdutoBtn) {
      editarProduto(editarProdutoBtn);
      return;
    }

    if (alvo.closest('.produto-cancelar-card')) {
      cancelarNovoProduto();
      return;
    }

    if (alvo.closest('.produto-criar-card-btn')) {
      adicionarProduto();
      return;
    }

    const editarServicoBtn = alvo.closest('.servico-editar-info');
    if (editarServicoBtn) {
      editarServico(editarServicoBtn);
      return;
    }

    if (alvo.closest('.servico-cancelar-card')) {
      cancelarNovoServico();
      return;
    }

    if (alvo.closest('.servico-criar-card-btn')) {
      adicionarServico();
      return;
    }

    const confirmarClique = alvo.closest('[data-confirm-click]');
    if (confirmarClique && !confirm(confirmarClique.dataset.confirmClick)) {
      evento.preventDefault();
      return;
    }

    // Favoritar não pode acionar a navegação do card que está por trás.
    if (alvo.closest('form[action*="/favoritar/"]')) return;

    const navegavel = alvo.closest('[data-url]');
    if (navegavel) navegar(navegavel);
  });

  document.addEventListener('change', evento => {
    const alvo = evento.target;
    if (!(alvo instanceof Element)) return;

    if (alvo.matches('.produto-categoria-select')) atualizarCategoriaProduto(alvo);
    if (alvo.matches('.servico-categoria-select')) atualizarCategoriaServico(alvo);
  });

  document.addEventListener('submit', evento => {
    const form = evento.target;
    if (!(form instanceof HTMLFormElement) || !form.dataset.confirm) return;

    if (!confirm(form.dataset.confirm)) evento.preventDefault();
  });

  document.addEventListener('error', evento => {
    if (evento.target instanceof HTMLImageElement) tratarErroImagem(evento.target);
  }, true);
}
//#endregion

//#region INICIALIZAÇÃO
// Liga só o que existe na página atual.
function iniciarPagina() {
  iniciarTema();
  iniciarMenuResponsivo();
  iniciarEventos();
  iniciarImagens();
  iniciarEnvioAutomaticoFotos();
  iniciarPreservacaoFotoConsumidor();
  iniciarMascaras();
  iniciarFormularioSuporte();
  iniciarClassificacaoLoja();
  iniciarCep();
  carregarFavoritos();
  carregarFavoritosHome();
}

document.addEventListener('DOMContentLoaded', iniciarPagina);
//#endregion

document.addEventListener('DOMContentLoaded', function () {
  // ---- Editar loja ----
  var btnEditar = document.querySelector('.info-editar-loja');
  var btnCancelar = document.querySelector('.info-loja-cancelar');
  var visualizacao = document.querySelector('.info-loja-visualizacao');
  var edicao = document.querySelector('.info-loja-edicao');

  if (btnEditar && btnCancelar && visualizacao && edicao) {
    edicao.style.display = 'none'; // começa escondido

    btnEditar.addEventListener('click', function () {
      visualizacao.style.display = 'none';
      edicao.style.display = 'block';
    });

    btnCancelar.addEventListener('click', function () {
      edicao.style.display = 'none';
      visualizacao.style.display = '';
    });
  }

  // ---- Excluir loja (pede confirmação) ----
  var formExcluir = document.querySelector('.info-excluir-form');

  if (formExcluir) {
    formExcluir.addEventListener('submit', function (e) {
      if (!confirm('Deseja excluir esta loja?')) {
        e.preventDefault();
      }
    });
  }
});

document.querySelectorAll('.info-comentario-card').forEach(function (card) {
  var edicao = card.querySelector('.info-comentario-edicao');
  if (!edicao) return; // comentário de outra pessoa, não tem botões

  var texto = card.querySelector(':scope > p');
  var acoes = card.querySelector('.info-comentario-acoes');
  var btnEditar = card.querySelector('.info-comentario-editar');
  var btnCancelar = card.querySelector('.info-edicao-cancelar');

  edicao.style.display = 'none'; // começa escondido

  btnEditar.addEventListener('click', function () {
    texto.style.display = 'none';
    acoes.style.display = 'none';
    edicao.style.display = 'block';
  });

  btnCancelar.addEventListener('click', function () {
    edicao.style.display = 'none';
    texto.style.display = '';
    acoes.style.display = '';
  });
});

document.querySelectorAll('.info-servico-card').forEach(function (card) {
  var editar = card.querySelector('.info-item-editar');
  var cancelar = card.querySelector('.info-edicao-cancelar');
  var visualizacao = card.querySelector('.info-item-visualizacao');
  var edicao = card.querySelector('.info-item-edicao');

  if (!editar || !edicao) return;

  editar.addEventListener('click', function () {
    visualizacao.style.display = 'none';   // esconde os textos
    edicao.style.display = 'block';        // mostra os campos para editar
  });

  cancelar.addEventListener('click', function () {
    edicao.reset();                        // desfaz o que foi digitado
    edicao.style.display = '';             // volta ao padrão do CSS
    visualizacao.style.display = '';
  });
});

//#region SALVAR FOTO AUTOMATICAMENTE
// Quando a pessoa escolhe uma foto numa tela de edição, o formulário é enviado na hora.
function iniciarEnvioAutomaticoFotos() {
  // Foto do perfil do consumidor
  const fotoConsumidor = document.getElementById('foto-consumidor');
  const formConsumidor = document.getElementById('formEditarConsumidor');

  if (fotoConsumidor && formConsumidor) {
    fotoConsumidor.addEventListener('change', function () {
      if (this.files.length) formConsumidor.submit();
    });
  }

  // Produtos e serviços que já estão cadastrados
  document.querySelectorAll(
    '.produto-card-salvo .produto-imagem-input, .servico-card-salvo .servico-imagem-input'
  ).forEach(function (input) {
    input.addEventListener('change', function () {
      if (input.files.length && input.form) input.form.submit();
    });
  });

  // Foto principal da loja já cadastrada
  document.querySelectorAll('.loja-foto-input-auto').forEach(function (input) {
    input.addEventListener('change', function () {
      if (input.files.length && input.form) input.form.submit();
    });
  });
}
//#endregion

//#region FAVORITOS NA PÁGINA INICIAL
const iconesCategoriasHome = {
  'Alimentos':  { cls: 'cat-alimentos',  icon: 'sl-cat-alimentos' },
  'Moda':       { cls: 'cat-moda',       icon: 'sl-cat-moda' },
  'Esportes':   { cls: 'cat-esportes',   icon: 'sl-cat-esportes' },
  'Construção': { cls: 'cat-construcao', icon: 'sl-cat-construcao' },
  'Saúde':      { cls: 'cat-saude',      icon: 'sl-cat-saude' },
  'Pets':       { cls: 'cat-pets',       icon: 'sl-cat-pets' },
  'Ambiente':   { cls: 'cat-ambiente',   icon: 'sl-cat-ambiente' },
  'Tecnologia': { cls: 'cat-tecnologia', icon: 'sl-cat-tecnologia' },
  'Beleza':     { cls: 'cat-beleza',     icon: 'sl-cat-beleza' },
  'Outros':     { cls: 'cat-outros',     icon: 'sl-cat-outros' }
};

async function carregarFavoritosHome() {
  const grid = document.getElementById('homeFavoritasGrid');
  if (!grid || grid.dataset.logado !== '1') return;

  const perfilUrl = grid.dataset.perfilUrl || '/perfil-consumidor/';
  const catUrl = grid.dataset.catUrl || '/CatAlimentos/';

  try {
    const resposta = await fetch(perfilUrl, {
      method: 'GET',
      credentials: 'same-origin',
      cache: 'no-store'
    });

    if (!resposta.ok || resposta.url.includes('/login')) return;

    const documento = new DOMParser().parseFromString(await resposta.text(), 'text/html');
    const cards = Array.from(documento.querySelectorAll('.favorito-card'));

    if (!cards.length) {
      grid.innerHTML = `
        <div class="home-favoritos-estado">
          <h3>Nenhuma loja favorita ainda</h3>
          <p>Clique no coração em qualquer loja para ela aparecer aqui em destaque.</p>
          <a class="btn-primary" href="${catUrl}">Explorar categorias</a>
        </div>
      `;
      return;
    }

    grid.innerHTML = '';

    cards.forEach(origCard => {
      const formOrig = origCard.querySelector('form[action*="/favoritar/"]');
      const idLoja = pegarIdLojaFavorito(formOrig);
      const nome = origCard.querySelector('.favorito-conteudo h2')?.textContent.trim() || 'Loja';
      const imgSrc = origCard.querySelector('.favorito-imagem')?.getAttribute('src') || '';

      let telefone = '';
      let categoria = 'Outros';
      origCard.querySelectorAll('.favorito-bloco').forEach(bloco => {
        const label = bloco.querySelector('.favorito-label')?.textContent.trim() || '';
        const valor = bloco.querySelector('span:last-child')?.textContent.trim() || '';
        if (label.startsWith('Telefone')) telefone = valor;
        if (label.startsWith('Categoria')) categoria = valor || 'Outros';
      });
      const endereco = origCard.querySelector('.favorito-endereco')?.textContent.trim() || '';
      const catInfo = iconesCategoriasHome[categoria] || iconesCategoriasHome.Outros;

      const article = document.createElement('article');
      article.className = 'loja-card home-fav-card u-pointer';
      if (idLoja) article.dataset.url = `/loja/${idLoja}/`;

      const capa = document.createElement('div');
      capa.className = 'loja-card-capa';

      const tag = document.createElement('span');
      tag.className = `loja-card-tag ${catInfo.cls}`;
      tag.innerHTML = `<span class="sl-icon ${catInfo.icon}" aria-hidden="true"></span> ${categoria}`;
      capa.appendChild(tag);

      if (imgSrc) {
        const img = document.createElement('img');
        img.className = 'u-cover-image';
        img.src = imgSrc;
        img.alt = nome;
        capa.appendChild(img);
      } else {
        const ph = document.createElement('div');
        ph.className = 'home-fav-placeholder';
        ph.innerHTML = '<span class="sl-icon sl-store" aria-hidden="true"></span>';
        capa.appendChild(ph);
      }

      if (formOrig) {
        const formClone = formOrig.cloneNode(true);
        const btnFav = formClone.querySelector('button');
        if (btnFav) btnFav.className = 'loja-card-fav';
        capa.appendChild(formClone);
      }

      const corpo = document.createElement('div');
      corpo.className = 'loja-card-corpo';

      const h3 = document.createElement('h3');
      h3.textContent = nome;
      corpo.appendChild(h3);

      if (telefone) {
        const pTel = document.createElement('p');
        pTel.className = 'loja-card-label';
        pTel.innerHTML = `<span class="sl-icon sl-phone" aria-hidden="true"></span> ${telefone}`;
        corpo.appendChild(pTel);
      }

      if (endereco) {
        const pEnd = document.createElement('p');
        pEnd.className = 'loja-card-label';
        pEnd.innerHTML = `<span class="sl-icon sl-pin" aria-hidden="true"></span> <span class="loja-card-endereco">${endereco}</span>`;
        corpo.appendChild(pEnd);
      }

      article.appendChild(capa);
      article.appendChild(corpo);
      grid.appendChild(article);
    });
  } catch (_) {
    grid.innerHTML = `
      <div class="home-favoritos-estado">
        <h3>Não foi possível carregar suas favoritas agora</h3>
        <a class="btn-secondary" href="${perfilUrl}">Abrir Minha conta</a>
      </div>
    `;
  }
}
//#endregion


//#region PRESERVAR FOTO DO CONSUMIDOR AO EDITAR
function iniciarPreservacaoFotoConsumidor() {
  const form = document.getElementById('formEditarConsumidor');
  const inputFoto = document.getElementById('foto-consumidor');
  const preview = document.getElementById('preview-consumidor');
  if (!form || !inputFoto || !preview || form.dataset.fotoPreservada) return;
  form.dataset.fotoPreservada = '1';

  form.addEventListener('submit', async function (evento) {
    if (form.dataset.reenviandoFoto === '1') return;
    if (inputFoto.files && inputFoto.files.length > 0) return;

    const srcAtual = preview.getAttribute('src');
    if (!srcAtual) return;

    evento.preventDefault();
    try {
      const resp = await fetch(srcAtual, { credentials: 'same-origin' });
      if (resp.ok) {
        const blob = await resp.blob();
        const nomeArquivo = srcAtual.split('/').pop().split('?')[0] || 'foto-perfil.png';
        const arquivo = new File([blob], nomeArquivo, { type: blob.type || 'image/png' });
        const dt = new DataTransfer();
        dt.items.add(arquivo);
        inputFoto.files = dt.files;
      }
    } catch (_) {
      // Se falhar, envia normalmente
    }

    form.dataset.reenviandoFoto = '1';
    form.submit();
  });
}
//#endregion


//#region MÁSCARAS E FORMATAÇÃO DE MOEDA
function somenteDigitos(valor) {
  return String(valor || '').replace(/\D/g, '');
}

function formatarCpf(valor) {
  const d = somenteDigitos(valor).slice(0, 11);
  if (d.length <= 3) return d;
  if (d.length <= 6) return `${d.slice(0, 3)}.${d.slice(3)}`;
  if (d.length <= 9) return `${d.slice(0, 3)}.${d.slice(3, 6)}.${d.slice(6)}`;
  return `${d.slice(0, 3)}.${d.slice(3, 6)}.${d.slice(6, 9)}-${d.slice(9)}`;
}

function formatarCnpj(valor) {
  const d = somenteDigitos(valor).slice(0, 14);
  if (d.length <= 2) return d;
  if (d.length <= 5) return `${d.slice(0, 2)}.${d.slice(2)}`;
  if (d.length <= 8) return `${d.slice(0, 2)}.${d.slice(2, 5)}.${d.slice(5)}`;
  if (d.length <= 12) return `${d.slice(0, 2)}.${d.slice(2, 5)}.${d.slice(5, 8)}/${d.slice(8)}`;
  return `${d.slice(0, 2)}.${d.slice(2, 5)}.${d.slice(5, 8)}/${d.slice(8, 12)}-${d.slice(12)}`;
}

function formatarTelefone(valor) {
  const d = somenteDigitos(valor).slice(0, 11);
  if (d.length <= 2) return d.length ? `(${d}` : '';
  if (d.length <= 7) return `(${d.slice(0, 2)}) ${d.slice(2)}`;
  return `(${d.slice(0, 2)}) ${d.slice(2, 7)}-${d.slice(7)}`;
}

function formatarCep(valor) {
  const d = somenteDigitos(valor).slice(0, 8);
  if (d.length <= 5) return d;
  return `${d.slice(0, 5)}-${d.slice(5)}`;
}

function formatarMoedaDigitacao(valor) {
  const digitos = somenteDigitos(valor).slice(0, 10);
  if (!digitos) return '';
  const numero = parseInt(digitos, 10) / 100;
  return 'R$ ' + numero.toLocaleString('pt-BR', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2
  });
}

function formatarMoedaValorInicial(valor) {
  const limpo = String(valor || '').replace(/R\$/g, '').trim();
  if (!limpo) return '';
  let normalizado = limpo;
  if (normalizado.includes(',') && normalizado.includes('.')) {
    normalizado = normalizado.replace(/\./g, '').replace(',', '.');
  } else if (normalizado.includes(',')) {
    normalizado = normalizado.replace(',', '.');
  }
  const num = Number(normalizado);
  if (!Number.isFinite(num) || num <= 0) return '';
  return 'R$ ' + num.toLocaleString('pt-BR', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2
  });
}

function desformatarMoedaParaBackend(valor) {
  const limpo = String(valor || '').replace(/R\$/g, '').replace(/\s/g, '');
  if (!limpo) return '';
  if (limpo.includes(',')) {
    return limpo.replace(/\./g, '').replace(',', '.');
  }
  return limpo;
}

function iniciarMascaras() {
  const aplicar = (seletor, fnFormatar, tipo) => {
    document.querySelectorAll(seletor).forEach(campo => {
      if (campo.dataset.mascaraPreparada) return;
      campo.dataset.mascaraPreparada = tipo;

      if (campo.value) {
        campo.value = tipo === 'moeda'
          ? formatarMoedaValorInicial(campo.value)
          : fnFormatar(campo.value);
      }

      campo.addEventListener('input', () => {
        campo.value = fnFormatar(campo.value);
      });
    });
  };

  aplicar('input[name="cpf"]', formatarCpf, 'digitos');
  aplicar('input[name="cnpj"]', formatarCnpj, 'digitos');
  aplicar('input[name="telefone"], input[name="telefone_loja"]', formatarTelefone, 'digitos');
  aplicar('input[name="cep"]', formatarCep, 'digitos');
  aplicar('input[name="preco_produto"], input[name="preco"]', formatarMoedaDigitacao, 'moeda');

  // Antes de enviar ao Django, converte para o formato exato esperado pela views.py
  document.addEventListener('submit', evento => {
    const form = evento.target;
    if (!(form instanceof HTMLFormElement) || evento.defaultPrevented) return;

    form.querySelectorAll('input[data-mascara-preparada]').forEach(campo => {
      const tipo = campo.dataset.mascaraPreparada;
      if (tipo === 'digitos') {
        campo.value = somenteDigitos(campo.value);
      } else if (tipo === 'moeda') {
        campo.value = desformatarMoedaParaBackend(campo.value);
      }
    });
  });
}
//#endregion


//#region FORMULÁRIO DE SUPORTE (SEM BANCO DE DADOS)
function iniciarFormularioSuporte() {
  const form = document.getElementById('formSuporte');
  const campo = document.getElementById('suporteMensagem');
  const feedback = document.getElementById('suporteFeedback');
  const gmailLink = document.getElementById('suporteGmailLink');
  if (!form || !campo || form.dataset.suportePreparado) return;
  form.dataset.suportePreparado = '1';

  form.addEventListener('submit', evento => {
    evento.preventDefault();
    const texto = campo.value.trim();

    if (!texto) {
      if (feedback) {
        feedback.textContent = 'Escreva seu problema ou dúvida antes de enviar.';
        feedback.classList.remove('u-hidden');
        feedback.classList.add('erro');
      }
      campo.focus();
      return;
    }

    const destino = form.dataset.email || 'StoreLinkOficialSuporte@gmail.com';
    const assunto = encodeURIComponent('Suporte StoreLink - Relato de problema');
    const corpo = encodeURIComponent(texto);

    const mailtoUrl = `mailto:${destino}?subject=${assunto}&body=${corpo}`;
    const gmailUrl = `https://mail.google.com/mail/?view=cm&fs=1&to=${encodeURIComponent(destino)}&su=${assunto}&body=${corpo}`;

    if (gmailLink) {
      gmailLink.href = gmailUrl;
      gmailLink.classList.remove('u-hidden');
    }

    if (feedback) {
      feedback.textContent = 'Abrindo seu e-mail com a mensagem preenchida para envio ao suporte. Se preferir, clique em "Abrir no Gmail Web".';
      feedback.classList.remove('u-hidden', 'erro');
    }

    window.location.href = mailtoUrl;
  });
}
//#endregion
