# P4 Market Mobile

![Python](https://img.shields.io/badge/Python-3.11%2B-520075?style=for-the-badge&logo=python&logoColor=white)
![Flet](https://img.shields.io/badge/Flet-1.1.4-9D00FF?style=for-the-badge&logo=flutter&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-Offline--First-2E1F47?style=for-the-badge&logo=sqlite&logoColor=white)
![Pytest](https://img.shields.io/badge/Tests-Pytest-00A854?style=for-the-badge&logo=pytest&logoColor=white)
![Version](https://img.shields.io/badge/Release-v2.0.0-520075?style=for-the-badge)

Aplicativo mobile **offline-first** desenvolvido em Python com Flet e SQLite para controle de compras de supermercado em tempo real, acompanhamento de orçamento, histórico de preços e análise de gastos.

---

## Contexto e Motivação

O P4 Market nasceu de uma necessidade prática: substituir anotações manuais em caderno durante as compras e superar a instabilidade de redes 4G/5G dentro de supermercados, onde aplicações web dependentes de conexão contínua perdem o estado da sessão.

A arquitetura foi projetada para operar inteiramente de forma local no dispositivo Android, com persistência automática a cada ação no carrinho, precisão monetária exata e interface ergonômica pensada para uso com uma mão.

---

## Funcionalidades Principais

### Carrinho Ativo e Motor Financeiro
* **Auto-save contínuo:** cada item adicionado, editado ou ajustado é gravado imediatamente no SQLite em uma sessão ativa (`EM_ANDAMENTO`), preservando o carrinho mesmo se o aplicativo for fechado.
* **Itens por unidade e por peso:** suporte completo a produtos unitários (`UN`) e vendidos por peso (`kg` / `g`), com conversão e arredondamento financeiro em `Decimal`.
* **Motor de promoções:** cálculo nativo para desconto percentual (`%`), preço promocional unitário/clube e campanhas do tipo `Leve X Pague Y` (tratando corretamente unidades excedentes).
* **Orçamento dinâmico configurável:** barra de progresso reativa com alertas visuais configuráveis (70% a 90% do limite) e aviso ao atingir ou ultrapassar 100%, sem bloquear a continuidade da compra.
* **Conciliação de caixa no fechamento:** permite aplicar desconto (`R$` ou `%`), acréscimo (`R$`) ou informar diretamente o valor final cobrado no caixa para que o aplicativo calcule a diferença automaticamente.
* **Busca rápida e autocomplete:** filtro instantâneo em memória (insensível a acentos e maiúsculas) no carrinho ativo e sugestão de produtos já comprados com comparativo em tempo real em relação ao último preço pago.
* **Comparador "Qual Compensa Mais?":** utilitário integrado para comparar embalagens de pesos, volumes ou quantidades diferentes normalizando o custo por `kg`, `L` ou `un`.

### Lista de Compras Prévia
* Checklist offline para planejar compras antes de ir ao mercado, com observações opcionais e contador de progresso.
* Envio direto de itens pendentes para o carrinho ativo (pré-preenchendo nome, categoria e histórico de preço) com marcação automática como comprado.

### Dashboard Analítico e Gamificação
* **KPIs por período (`7 dias`, `30 dias`, `Tudo`):** total gasto, economia gerada em promoções, ticket médio e taxa de adesão ao orçamento.
* **Feedback gamificado:** mensagens personalizadas e selos de desempenho ao finalizar cada compra com base no limite definido ou na média histórica.
* **Visualizações nativas:** gráfico comparativo **Orçado vs. Realizado** e **Raio-X por Categoria** (Mercearia, Açougue, Hortifruti, Laticínios, Padaria, Bebidas, Limpeza, Higiene e Outros).
* **Evolução de preços (inflação pessoal):** linha do tempo por produto exibindo menor preço, maior preço, preço médio, variação acumulada e o estabelecimento onde o menor valor foi encontrado.

### Experiência Visual e Portabilidade de Dados
* **Tema dinâmico:** alternância em tempo real entre modo **Sistema**, **Escuro** e **Claro** (paleta de alto contraste pensada para ambientes iluminados), com suporte a `SafeArea` no Android e Splash Screen animada.
* **Exportação e backup:** cópia rápida de resumo formatado para compartilhamento, exportação do histórico completo em CSV (`utf-8-sig`, delimitador `;`) e backup/restauração integral do banco em JSON com validação de schema e transação atômica.

---

## Arquitetura e Estrutura do Projeto

O projeto segue separação estrita em camadas, mantendo domínio, persistência e regras financeiras desacoplados da camada de interface Flet:

```text
P4_Market_Mobile/
├── main.py                         # Ponto de entrada, SafeArea, tema e navegação em 3 abas
├── pyproject.toml                  # Metadados e manifesto de empacotamento Android (Flet)
├── assets/                         # Ícone do app e splash nativa Android (1024x1024)
├── core/
│   ├── config.py                   # Constantes, cores base e resolução segura de diretórios
│   └── database.py                 # Conexão transacional SQLite (WAL, FK) e migrações idempotentes
├── models/                         # Dataclasses imutáveis (frozen, slots) e enums de domínio
├── repositories/                   # Camada CRUD 100% parametrizada (compras, lista, config, backup)
├── services/                       # Regras puras em Decimal (cálculo, gamificação, preços, CSV/JSON)
├── ui/
│   ├── theme.py                    # Design System dinâmico (PaletaTema clara e escura)
│   ├── components/                 # Modais, cards, gráficos nativos, barra de orçamento e splash
│   └── views/                      # Telas principais: CarrinhoView, ListaView e DashboardView
└── tests/                          # Suíte automatizada de testes unitários, integração e smoke tests
```

---

## Decisões Técnicas e Segurança

* **Precisão monetária:** aritmética financeira executada com `decimal.Decimal` (`ROUND_HALF_UP`) e persistência de valores em centavos como `INTEGER` no SQLite, evitando erros de ponto flutuante.
* **Resiliência offline:** SQLite configurado com `PRAGMA journal_mode = WAL`, `PRAGMA foreign_keys = ON`, transações via context manager com rollback automático e migrações de schema idempotentes via `PRAGMA table_info`.
* **Segurança de dados:** consultas SQL exclusivamente parametrizadas (`?`) com escape explícito em buscas `LIKE`, proteção contra CSV Formula Injection na exportação e validação estrita de schema e tamanho máximo na restauração de backups JSON.
* **Qualidade contínua:** tipagem estática nas camadas da aplicação, validação via AST de desacoplamento do Flet nos serviços/repositórios e suíte com mais de 330 testes automatizados executados sob `pytest -W error`.

---

## Como Executar Localmente

### Pré-requisitos
* Python 3.11 ou superior
* Git

### Instalação e Execução

```bash
# Clone o repositório
git clone [https://github.com/Pablo-Cardoso-23/P4_Market_Mobile.git](https://github.com/Pablo-Cardoso-23/P4_Market_Mobile.git)
cd P4_Market_Mobile

# Crie e ative o ambiente virtual
python3 -m venv .venv
source .venv/bin/activate  # No Windows: .venv\Scripts\activate

# Instale as dependências
pip install flet==1.1.4 pytest

# Execute o aplicativo em modo padrão
python main.py

# Ou execute com Hot Reload recursivo durante o desenvolvimento
flet run -r main.py
```

### Executar Testes Automatizados

```bash
pytest -v -W error
```

---

## Build para Android (APK)

O projeto possui manifesto configurado em `pyproject.toml` para empacotamento direto via CLI do Flet:

```bash
flet build apk -v
```

Ao final do processo, o instalador é gerado em `build/apk/app-release.apk`. No ambiente Android, o banco `p4_market.db` e os arquivos exportados em `exports/` são gravados automaticamente no diretório de armazenamento do aplicativo (`FLET_APP_STORAGE_DATA`).

---

## Desenvolvimento Assistido por IA

Este projeto foi construído em um fluxo colaborativo de engenharia de software assistido por Inteligência Artificial:

* **Concepção, Arquitetura e Validação Humana:** definição do problema real, requisitos funcionais, direção visual, revisão de código, testes em campo no dispositivo Android e decisões de produto conduzidas pelo autor do projeto.
* **Apoio de IA (Google Gemini / Antigravity):** utilizado como parceiro técnico na estruturação incremental das etapas, geração e refatoração de código Python/Flet, elaboração de suítes de testes automatizados com `pytest` e diagnóstico de compatibilidade de APIs do Flet 1.1.4.

---

## Autor

**Pablo Henrique Cardoso Ramos**  
GitHub: [Pablo-Cardoso-23](https://github.com/Pablo-Cardoso-23)

---
