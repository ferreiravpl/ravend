# Arquitetura do Ravend

Como o plugin funciona por dentro: camadas, fluxo, onde cada coisa mora, o que é garantido por código e o que depende do modelo seguir instruções. Para *usar* o Ravend, o [README](../README.md) basta.

Mantenha este documento junto com o código: uma mudança de estrutura (arquivo novo, módulo novo, etapa nova) atualiza a seção correspondente no mesmo PR.

## Sumário
- [Visão geral](#visão-geral)
- [Camadas](#camadas)
- [Linguagens e formatos](#linguagens-e-formatos)
- [Diretórios](#diretórios)
- [Instalação e distribuição](#instalação-e-distribuição)
- [O fluxo: quem decide o próximo passo](#o-fluxo-quem-decide-o-próximo-passo)
- [Uma sessão por dentro (hooks)](#uma-sessão-por-dentro-hooks)
- [Quality gate](#quality-gate)
- [`ravend auto` (sem supervisão)](#ravend-auto-sem-supervisão)
- [Integração com MCPs](#integração-com-mcps)
- [Dados locais](#dados-locais)
- [Módulos do runtime](#módulos-do-runtime)
- [Código × prompt: o que é garantido](#código--prompt-o-que-é-garantido)
- [Testes e evals](#testes-e-evals)
- [Catálogo de arquivos](#catálogo-de-arquivos)
- [Pontos de atenção](#pontos-de-atenção)
- [Glossário](#glossário)

## Visão geral

Ravend é um plugin do Claude Code. Um plugin pode trazer *skills* (instruções que viram comandos `/ravend:…`), *agents* (subagentes com contexto próprio), *hooks* (scripts disparados por eventos da sessão) e arquivos auxiliares. O Ravend usa os quatro.

A regra que guia a arquitetura: **o que precisa ser garantido roda em código Python, não em instrução de prompt.** O modelo pode esquecer ou ignorar uma instrução; um script que lê um exit code ou um hook que bloqueia a sessão, não.

> **Em linguagem natural:** pense numa linha de montagem. O Claude é o operário habilidoso. As skills são os procedimentos na parede. O runtime (`ravend_lib`) é o inspetor com régua de verdade e também o quadro que diz qual é a próxima estação. Os hooks são a catraca na saída da fábrica.

## Camadas

| Camada | Onde | Formato | Responsabilidade |
|---|---|---|---|
| **Prompts** | `skills/`, `agents/` | Markdown + frontmatter YAML | Como executar cada etapa. Lidos pelo modelo. |
| **Runtime** | `scripts/` | Python (só biblioteca padrão) | O que é garantido: ordem das etapas (`next`), gate, registros de estado, hooks, MCPs, runner sem supervisão. |
| **Integração** | `.claude-plugin/`, `hooks/` | JSON | Como o Claude Code descobre, instala e conecta o plugin. |
| **Dados locais** | `~/.ravend/` (fora do repo) | JSON, Markdown | Perfil do gate, specs, registros, lições. Um por dev, por projeto. |
| **Qualidade** | `tests/`, `evals/` | Python, YAML, Bash | Testes do runtime e avaliações do comportamento do modelo. |

```mermaid
flowchart LR
  DEV["Dev"] -->|"/ravend:start, continue, doctor"| CC["Claude Code"]
  subgraph PLUGIN["Plugin Ravend"]
    SK["skills/*/SKILL.md<br/>como executar"]
    AG["agents/*.md<br/>quem faz isolado"]
    HK["hooks/hooks.json<br/>quando disparar"]
    RV["scripts/ravend.py → ravend_lib<br/>o que é garantido"]
    AU["scripts/ravend_auto.py<br/>loop sem supervisão"]
  end
  CC -->|"carrega sob demanda"| SK
  CC -->|"Agent tool"| AG
  CC -->|"eventos"| HK -->|"ravend.py hook"| RV
  SK -->|"ravend.py next / gate / task done / ..."| RV
  RV <-->|"lê e grava"| DATA[("~/.ravend/projects/id")]
  RV -->|"executa"| CMDS["Comandos do projeto<br/>mvn, gradle, npm, playwright"]
  AU -->|"claude -p por etapa"| CC
  AU -->|"next, gate full, registros"| RV
  CC -.->|"MCPs escolhidos"| MCP["MCPs do dev"]
```

## Linguagens e formatos

Nada é compilado e não há dependências externas: `python3`, `git` e o Claude Code bastam.

| Formato | Onde | Por quê |
|---|---|---|
| Markdown + frontmatter YAML | skills, agents, references | Formato exigido pelo Claude Code. O frontmatter (`name`, `description`, `argument-hint`, `model`, `tools`) é configuração; o corpo é o prompt. Corpo em inglês (menos tokens); `description` e `argument-hint` em pt-BR, entre aspas (um `#` sem aspas vira comentário YAML). |
| Python 3.8+, só biblioteca padrão | scripts, tests | Já existe em todo Linux/macOS de dev; zero `pip install`. |
| JSON | manifestos, hooks, `profile.json`, `state.json` | Exigido pelo Claude Code e lido nativamente pelo Python. |
| YAML | `evals/*/case.yaml` | Formato do `claude plugin eval`. |
| Bash | `evals/*/scaffold.sh`, `evals/fixtures/` | Monta o repositório de teste dos evals. |

## Diretórios

```
ravend/
├── .claude-plugin/        plugin.json (nome, versão) · marketplace.json (o repo é o próprio marketplace)
├── hooks/hooks.json       liga 4 eventos da sessão a `ravend.py hook <evento>`
├── scripts/
│   ├── ravend.py          ponto de entrada da CLI (hooks, skills, comando `ravend`)
│   ├── ravend_lib/        o runtime, um módulo por responsabilidade (ver "Módulos do runtime")
│   └── ravend_auto.py     `ravend auto`: o pipeline sem supervisão
├── skills/                um diretório por comando /ravend:<nome>
│   ├── start/ continue/ doctor/                  ← dia a dia
│   ├── init/ spec/ build/ verify/ review/ ship/ remember/   ← etapas e utilidades
│   ├── build/references/clean-code.md            ← padrão de clean code (build, implementer, verifier, reviewer)
│   ├── review/references/lenses.md               ← checklists das lentes de risco
│   ├── api-tests/ event-tests/ e2e-playwright/   ← como escrever testes
│   └── stack-spring/ stack-quarkus/ stack-angular/ stack-react/
│       stack-terraform/ stack-helm/ stack-github-actions/  (+ references/)
├── agents/                reviewer, verifier, implementer
├── tests/                 testes do runtime e do ravend auto (unittest)
├── evals/                 avaliações do comportamento do modelo (+ fixtures/make-shop.sh)
├── docs/ARCHITECTURE.md   este documento
├── CHANGELOG.md          uma linha por mudança em cada versão; o aviso de atualização mostra as linhas entre a versão instalada e a publicada
├── README.md · CLAUDE.md · LICENSE · .gitignore · imgs/
```

Nada deste repositório é copiado para o projeto onde o dev trabalha. O que o Ravend produz vai para `~/.ravend/`; no projeto ficam só o código, os testes e o PR.

## Instalação e distribuição

| Instalador | Quando | Faz | Grava em |
|---|---|---|---|
| `/plugin install ravend --marketplace ferreiravpl/ravend` | uma vez por máquina | Lê `marketplace.json` → `plugin.json` e copia o plugin para o cache, numa pasta por versão. | `~/.claude/plugins/cache/ravend/ravend/<versão>/` |
| `/ravend:init` | uma vez por repositório, por dev | Detecta stacks e o que o CI roda, monta o `profile.json` (podendo partir do perfil de um repo irmão), marca áreas de risco e repos relacionados, escreve `project.md`, pergunta quais MCPs usar, oferece o comando de terminal e termina com o `doctor`. Rodando de novo, pergunta o que refazer. | `~/.ravend/projects/<id>/` |
| `ravend.py install-cli` | opcional | Grava um script `ravend` que acha a versão instalada (via `installed_plugins.json`) e repassa tudo ao `ravend.py`. | `~/.local/bin/ravend` |

O Claude Code atualiza o plugin pela `version` do `plugin.json`: publicar sem subir a versão = quem já instalou não recebe. Não existe gancho de instalação para plugins, por isso a configuração conversada acontece no `/ravend:init`, e o hook `SessionStart` avisa quando o repositório ainda não tem perfil.

## O fluxo: quem decide o próximo passo

A ordem das etapas existe **num lugar só**: `next_action` em `ravend_lib/flow.py` (`ravend next` na CLI). O `/ravend:continue`, o `/ravend:start` e o `ravend auto` só perguntam e executam.

```mermaid
flowchart TD
  S["Spec<br/>escreve critérios e tasks"] -->|"small, bug"| B
  S -->|"large"| A{{"Você aprova a spec"}}
  S -->|"trivial: sem spec"| T["build direto + gate full"]
  A --> B["Build<br/>próxima task: teste, código, refactor, gate fast, commit"]
  B -->|"todas as tasks prontas"| V["Verify<br/>gate full + critério × teste"]
  V -->|"vermelho ou sem teste"| F["Corrigir<br/>o estado sabe o que falhou"]
  V -->|"verde e coberto"| R["Review<br/>agente com contexto limpo"]
  R -->|"P0/P1"| F
  F -->|"o código mudou"| V
  F -->|"2 rodadas ou o mesmo P0/P1"| H{{"Para e chama você"}}
  R -->|"aprovado"| P{{"Você autoriza o PR"}}
  P --> C["CI do PR<br/>ravend ci lê os checks"]
  C -->|"vermelho ou review de um colega"| F
  C -->|"verde"| M{{"O merge é seu"}}
```

Uma spec que toca uma **área de risco** (`profile.risk`) pede aprovação humana registrada antes do build, qualquer que seja o tier, e só passa do review quando ele cobriu as lentes daquela área.

**Spec multi-repo.** Uma spec pode editar repos irmãos: `repos: ../contracts, ../consumer` no frontmatter (caminhos relativos ao *repo de origem*, o que guarda a spec) e `— repo: <pasta>` em cada task (ausente = origem). Os **repos participantes** são os que têm task. Cada repo precisa de profile próprio e é identificado nos registros pelo `project_id`. A spec sempre pede aprovação registrada pelo runtime, que grava o conjunto de repos aprovado; mudou o conjunto, volta para `approve`. Cada repo usa o próprio gate, profile, área de risco e branch base; a lente `contract` é exigida; no fim, em vez de `ship`, o `next` responde `handoff` (a abertura dos PRs entre repos está na [#10](https://github.com/ferreiravpl/ravend/issues/10)).

O que `next_action` lê, nesta ordem:

| Situação no disco | Ação |
|---|---|
| Nenhuma spec ativa / várias sem a da branch atual | `start` / `choose` |
| `status: done` ou `abandoned` | `done` |
| Spec multi-repo com repo inexistente, sem profile, com nome repetido, sem task, ou task com `repo:` fora de `repos:` | `answer` |
| `status: draft` com `BLOCKING:` em *Open questions* | `answer` |
| `status: draft` | `approve` |
| Spec multi-repo sem aprovação, ou com repos diferentes dos da última aprovação | `approve` (com `repos`) |
| Tasks ou diff tocam `profile.risk` e não há aprovação em `state.json → approvals` | `approve` (com `risk`) |
| Task `- [ ] T<n>` pendente (a primeira com as `deps` prontas) | `build` (com `task`, `repo`, `repo_path`; multi-repo: `parallel: false`) |
| Spec multi-repo, tasks prontas e algum repo fora da branch da spec | `human` (com `off_branch` e o `git switch` em `command`): trocar o checkout é decisão do dev, e os registros continuam valendo ao voltar |
| Sem verificação registrada para a impressão digital atual | `verify` |
| Correção pequena (≤ `SMALL_FIX_LINES` = 30 linhas, `git diff --numstat` somado nos repos, desde a última verificação verde; o último review independente sem P0) | `verify` com `light` e `since` (a árvore verificada): só `gate fast --since <since>`, sobre tudo o que mudou desde ela, commitado ou não; só esse gate conta. Verde (ou nenhum passo se aplica) → segue como verificada; vermelho → `fix` (`verify`, `gate fast vermelho`) |
| Última verificação deste código falhou | `fix` (`verify`) ou `human` após o limite |
| Sem review registrado para este código, ou sem as lentes exigidas | `review` (com `lenses`) |
| Correção pequena desde o último review independente, sem P0 nele e com as lentes exigidas cobertas | `review` com `self_check` e `since`: o orquestrador confere o diff e grava `"self": true`; `review record` recusa a conferência fora dessa condição e ela herda as lentes daquele review |
| Último review com P0/P1 | `fix` (`review`), ou `human` se repetiu os mesmos P0/P1 ou passou do limite |
| Tudo verde e aprovado neste código | `ship` (multi-repo: `handoff`) |
| `status: shipped`, árvore suja ou commits fora do PR | `ship` (só envia) |
| `status: shipped`, review de outra pessoa (`CHANGES_REQUESTED` ou `COMMENTED`) sobre o HEAD do PR, não respondido | `fix` (`pr-review`, com `reviews`) |
| `status: shipped`, sem CI registrado para o HEAD ou CI pendente | `ci` |
| CI vermelho | `fix` (`ci`, com `logs`) ou `human` após o limite |
| CI verde / PR mergeado | `merge` (humano) / `done` |

**Impressão digital da árvore** (`tree_fingerprint` em `core.py`): copia o índice do git para um arquivo temporário, faz `git add -A` nele e `git write-tree`. É um hash do conteúdo de todos os arquivos, commitados ou não, sem tocar no índice real. As configurações de IDE (`.idea/`, `.vscode/`, em qualquer pasta) ficam de fora: o editor as reescreve sozinho, e isso não pode invalidar um verify ou um review. Toda verificação e todo review são registrados com ela, num mapa `{project_id: impressão digital}` com uma entrada por repo participante (registros antigos, com um `fingerprint` só, valem para o repo de origem); se qualquer arquivo de qualquer repo mudar, o registro deixa de valer e o passo é refeito. O review guarda também a impressão digital do diff (`diff_fingerprint`: o patch da árvore contra o início da mudança, sem ids de blob nem números de linha) e continua valendo quando só a base entrou na branch (merge da main ou rebase) e os hunks da mudança são os mesmos; o verify, preso à árvore inteira, roda de novo no código combinado. Na própria branch base, ou sem diff, essa impressão não existe.

**Base da comparação** (`base_branch` em `core.py`): a base do projeto (`git.base_branch`, depois `origin/HEAD`, `main`/`master`/`develop`), a menos que a branch atual seja de uma spec empilhada. Uma spec começada da branch de outra spec ainda aberta é comparada com essa branch (a que tem mais commits além da base do projeto, local e do `origin`: duas specs que trouxeram a mesma `origin/main` não são empilhadas), e com isso o gate full, o review, a lista de comentários e o PR (`$RV project` → `base_branch`) cobrem só os commits dela. A base volta para a do projeto quando a spec-pai fica `done` ou quando, depois do PR, a branch dela some do origin. `base: <branch>` no frontmatter da spec escolhe a base à mão.

**Registros feitos pelo runtime, não à mão** (para o `next` nunca ler um arquivo reformatado pelo modelo):

| Comando | Grava |
|---|---|
| `ravend task done <slug> T3` | marca a task em `spec.md`, loga e passa a spec para `in-progress` |
| `ravend verify record <slug> [--uncovered …]` | `state.json → verify[]`, com o resultado do último `gate full` **de cada repo participante** (o desta pasta, numa spec de um repo); recusa se esse gate não rodou no código atual de algum deles ou se algum repo de uma spec multi-repo não está na branch da spec |
| `ravend review comments <slug>` | `specs/<slug>/comments.md`: todo comentário que o diff da spec acrescenta (em cada repo, desde a branch base), com `arquivo:linha`. O build poda e o reviewer julga a lista inteira, sem amostragem. Como roda logo antes de chamar o reviewer, guarda em `state.json → handed_to_reviewer` o código entregue a ele |
| `ravend review record <slug> --file <json>` (ou JSON na entrada) | `state.json → reviews[]` e `review-N.md`; o veredito é derivado (qualquer P0/P1 = `CHANGES_REQUESTED`); vale para o código entregue ao reviewer (`handed_to_reviewer`, se nenhuma verificação foi registrada depois), não para o que mudou enquanto ele lia: uma correção aplicada antes do registro vira diferença que o `next` trata; recusa `--file` dentro do repositório e, em spec multi-repo, repo fora da branch da spec |
| `ravend spec approve <slug>` | status `approved` e uma entrada em `state.json → approvals` (a única aprovação que vale para área de risco e para spec multi-repo, com `repos`: os `project_id` aprovados) |
| `ravend spec shipped <slug> --pr URL` | status `shipped` e o link do PR; daí em diante o `next` acompanha o CI |
| `ravend ci <slug> [--wait N]` | `state.json → ci[]` por commit (`pass`/`fail`/`pending`, checks que falharam, trecho dos logs em `runs/ci-*`); com o PR mergeado, a spec vira `done`. Também grava em `reviews` os reviews pendentes: de quem não é o autor do PR, sobre o HEAD, pedindo mudança ou comentando (um review de um commit anterior já foi respondido pelo push seguinte). Sem `gh`: `--state pass\|fail\|pending`. `--answered`: move os pendentes para `state.json → reviews_answered` (respondidos sem mudar código) |
| `ravend spec done\|abandon <slug>` | fecha a spec à mão |

O limite de rodadas vem de `profile.flow.max_fix_rounds` (padrão 2), contado separadamente para verify, review e CI.

## Uma sessão por dentro (hooks)

Os hooks rodam em toda sessão do Claude Code e saem sem fazer nada em repositórios sem perfil.

| Hook | Timeout | Faz | Por que é hook |
|---|---|---|---|
| `SessionStart` | 15 s | Com versão mais nova publicada, injeta o aviso de atualização com uma linha por mudança do `CHANGELOG.md` e o comando de atualizar, para o modelo avisar o dev antes de rodar qualquer comando (o `plugin.json` e o `CHANGELOG.md` do `main` no GitHub, lidos com timeout de 2 s e cache de 12 h em `RAVEND_HOME/update-check.json`; falha de rede é silenciosa). Injeta o comando literal do CLI (`python3 <raiz do plugin>/scripts/ravend.py`, sempre pelo caminho absoluto, um comando por chamada: variável de shell, `;`, `&&`, pipe e redirecionamento são negados em headless), a regra de idioma (falar com o dev em pt-BR, mesmo com demanda/código em inglês; comentários, identificadores, logs e commits seguem a regra escrita do repositório, senão o idioma dos comentários existentes, e só sem nenhum dos dois caem em pt-BR), projeto, pasta de dados, stacks, MCPs escolhidos, notas, índice de lições e specs ativas (com a dica de `/ravend:continue`). Exporta `RAVEND_ROOT`, `RAVEND_DATA`, `RAVEND_SESSION_ID`. | O modelo sempre começa sabendo onde estão as coisas. Lista também os outros repositórios da mesma organização clonados ao lado (`ecosystem`), com quem usa este. |
| `PreToolUse` (Edit/Write) | 10 s | Nega edição de `protected_paths` e de `related_repos`; nega qualquer edição do `reviewer` e edição fora de caminhos de teste do `verifier` (pelo `agent_type` do input). Com spec multi-repo ativa, um arquivo num repo do conjunto aprovado usa o root e o profile **daquele** repo (liberado mesmo se for `related_repos`); um repo irmão com profile fora do conjunto é negado — antes da aprovação, o conjunto é só a origem. | Uma negação do harness não pode ser ignorada. Agents de plugin não aceitam `hooks:` no frontmatter, por isso o hook do plugin identifica o agente. |
| `PreToolUse` (Bash, MCPs de cloud/git) | 10 s | Nega comandos que mudam infra real, fazem deploy, merge, publicação ou mexem em segredos (`INFRA_DENY` + `profile.guard.deny`), ignorando texto entre aspas e heredocs; para o `reviewer`, também comandos que escrevem. `RAVEND_GUARD=off` desliga. | Evita o acidente "o agente consertou produção". É uma proteção, não uma sandbox. |
| `PostToolUse` (Edit/Write) | 60 s | Roda o formatter do arquivo editado, com o profile do repo do arquivo (spec multi-repo). | Formatação determinística, sem tokens. |
| `Stop` | 1800 s | Só com build armado (`ravend arm`): se o código mudou desde o último gate fast verde, roda o gate e bloqueia o encerramento se falhar. Numa spec multi-repo, o `arm` grava os repos aprovados em `armed.json → repos` e o hook roda o gate fast do repo da sessão e de cada repo armado ou aprovado que mudou (repo sumido ou sem passos vira aviso, não bloqueio). Após 3 bloqueios, libera e pede um humano. | Impede o "pronto!" com teste quebrado. |

## Quality gate

Uma lista de comandos **do próprio projeto** em `profile.json`. O Ravend decide quais rodar, onde, com quais arquivos e por quanto tempo; o veredito é o exit code.

1. **Arquivos alterados:** fast = árvore de trabalho vs HEAD + não rastreados; full = desde o início da mudança (`change_start` em `core.py`: o `merge-base` com a branch base ou com a cópia dela no `origin`, o mais novo dos dois, para um merge da `origin/main` sem atualizar a `main` local não trazer as mudanças dela). O review e a lista de comentários partem do mesmo ponto: `$RV project` → `change_start`, que as skills entregam ao reviewer. Configurações de IDE nunca contam (nem para o gate, nem para as áreas de risco).
2. **`when`:** se nenhum arquivo alterado casa com o glob, o passo é pulado.
3. **Placeholders:** `{files}`, `{java_tests}`, `{gradle_tests}`, `{base}` (sempre o nome da branch base, porque scripts de projeto montam `origin/{base}` com ele). Placeholder vazio = passo pulado. Quando muda código de `src/main` num módulo Quarkus/Spring, `{java_tests}`/`{gradle_tests}` incluem também o menor teste do módulo com `@QuarkusTest`/`@SpringBootTest`: um bean novo com dependência não satisfeita só falha ao subir a aplicação, nunca no teste do próprio bean.
4. **Execução:** grupo de processos próprio (mata tudo no timeout), saída em memória e em `runs/`.
5. **Relatório:** só as linhas com cara de erro (até 25) e o final da saída.
6. **Estado:** `state/<pasta>/last-gate-<modo>.json` e, se passou, a impressão digital em `green.json`.

**Gate × CI:** `detection.ci_workflows` lê os workflows do GitHub Actions (sem dependência de YAML): os `run:` como linhas de shell (`shell_commands` descarta comentários, corpo de heredoc e chamadas às funções do próprio script), os gatilhos (um workflow só `workflow_call` não é o CI do repositório) e os workflows reutilizáveis que cada job chama, lidos deste repositório ou de um clone do repositório deles ao lado, só com os jobs que rodam para quem chama (um job com `if: inputs.x != ''` fica de fora quando o `with:` não passa `x`). O `doctor` compara ferramenta + subcomando (com o perfil Maven, como `-Dnative`; sem wrappers como `fvm` e `docker run <imagem>`; um passo `bash <script>` vale pelo que o script roda) com os passos do `gate.full`, avisando o que só o CI roda e os workflows chamados que não conseguiu ler. Também avisa (`native_gap`) quando um módulo tem perfil native no pom (`detection.native_profiles`: pelo id ou pelo que o perfil liga) e nem o gate full nem o CI constroem a imagem native: uma falha só do native (reflexão, recursos) apareceria em produção.

Passos com `needs_app` sobem a aplicação (`profile.app`), esperam o healthcheck e derrubam no fim. Para não disputar portas, o gate segura o lock `state/app.lock` enquanto a app roda, e `app start` recusa se a app de outra pasta ainda está viva.

## `ravend auto` (sem supervisão)

`ravend_auto.py` roda o pipeline sem sessão interativa. O controle é um loop Python que pergunta `next_action` a cada volta; o modelo é chamado por etapa com `claude -p` e precisa responder num JSON Schema fixo.

- **Sempre num worktree** irmão (`../<repo>-<slug>`, branch da feature). Lock por pasta (`state/<pasta>/run.lock`): uma execução por pasta, várias em paralelo em pastas diferentes.
- **O gate full é rodado pelo script** depois do verify, e o próprio script registra a verificação. O modelo não consegue declarar verde. Num `verify` com `light`, o script roda só o gate fast, sem chamar o modelo.
- **Review:** se a skill não conseguiu registrar o review neste código, o runner registra, reaproveitando o JSON completo do reviewer quando a skill chegou a guardá-lo.
- **Etapa que não muda o estado** (mesma ação e mensagem duas vezes) → para com saída 3, em vez de entrar em loop.
- **Depois do PR** (`--pr`): o script acompanha o CI com `ci_check` (até `profile.ci.wait_minutes`, padrão 30), sem o modelo. PR ainda sem nenhum check conta como "rodando" por 2 minutos, porque o GitHub os cria alguns segundos depois do push; passado isso, vale como repositório sem CI. Vermelho → rodada de `fix` (com os logs), verify, review e ship de novo; review de um colega → rodada `fix-pr-review` (lê os comentários, corrige e escreve as respostas em `specs/<slug>/pr-replies.json`, que o ship publica depois do push); verde → sai com 0 esperando o merge.
- **Repos relacionados:** passados com `--add-dir`; o hook mantém só leitura.
- **Spec multi-repo:** recusada com saída 2 (precisaria de um worktree por repo); o caminho é o interativo.
- **Skills da mesma versão do runtime:** se o checkout em execução não é o plugin instalado, passa `--plugin-dir` com ele.
- **Permissões por etapa** (`--allowedTools`): ferramentas base, `ravend.py`, cada comando do gate/app (o texto fixo até o primeiro placeholder, mais argumentos: `npx eslint {files}` libera `npx eslint *`, nunca `npx *`), os MCPs escolhidos só nas etapas do papel, `mcp__playwright` no verify se não houver MCP de navegador, `gh` só no ship (no `fix-pr-review`, só `gh pr view` e a leitura dos comentários do PR).
- **MCPs de escopo local** ficam registrados pelo caminho da pasta principal; o runner os copia para um arquivo temporário (0600, apagado no fim) e passa com `--mcp-config`.
- Saídas: `0` concluído ou pausado de propósito · `1` erro inesperado · `2` configuração · `3` precisa de você.

## Integração com MCPs

O Ravend não traz MCPs próprios: descobre os do dev (`ravend mcp`) e pergunta, no `/ravend:init`, quais usar em cada papel.

- **Descoberta:** `~/.claude.json` (escopos user e local), `.mcp.json` do repo e `claude mcp list` (plugins, conectores do claude.ai, status). Guarda só nome, origem, transporte, uma dica (host da URL ou nome do pacote) e o prefixo `mcp__<nome normalizado>`; argumentos com valores, env e headers nunca saem.
- **Papéis** (`ROLES` em `mcp.py`, a fonte da verdade): `issues`, `git`, `context`, `docs`, `knowledge`, `design`, `browser`, `api`, `database`, `observability`, `cloud`, cada um com as etapas onde vale.
- **Escolha:** `profile.json → "integrations": {"<papel>": ["<servidor>"]}`. A sessão mostra as escolhas no início; cada skill lê `integrations` em `ravend.py project`; o `ravend auto` libera cada MCP só nas etapas do papel.

## Dados locais

```
~/.ravend/projects/<id>/            ← id vem do remote origin: igual em todo clone e worktree
├── profile.json        gate, formatters, app, paths protegidos, integrations, flow, risk, related_repos, ci, guard
├── project.md          notas do projeto (≤ 40 linhas), injetadas no início da sessão
├── knowledge/          index.md + uma lição por arquivo (/ravend:remember)
├── specs/<slug>/       spec.md · verify.md · review-N.md · state.json (approvals[].repos, verify[]/reviews[].fingerprints, reviews[].diffs) · evidence/
├── runs/               gate-<modo>-<data>-<pid>/ · auto-<data>-<pid>/ · ci-<data>-<pid>/ · app-*.log
└── state/
    ├── app.lock        lock da aplicação, compartilhado entre pastas
    └── <pasta>-<hash>/ last-gate-*.json · green.json · armed.json · stop-blocks.json · app.json · run.lock
```

Prós: vários devs no mesmo repo sem conflito nem lixo no git; cada um com seus comandos e MCPs; apagar a pasta "desinstala" o Ravend daquele projeto. Contras: specs e reviews não chegam ao time (o que o time vê é o corpo do PR); trocar de máquina exige `/ravend:init` de novo ou copiar o `profile.json`.

## Módulos do runtime

`scripts/ravend.py` só chama `ravend_lib.cli.main`. O pacote não tem dependências circulares: cada módulo importa apenas os que vêm antes nesta tabela.

| Módulo | Responsabilidade | Principais nomes |
|---|---|---|
| `core.py` | Identidade do projeto, pastas de dados, JSON/perfil, git, locks, impressão digital | `project_id`, `data_dir`, `state_dir`, `file_lock`, `load_profile`, `base_branch`, `change_start`, `changed_files`, `tree_fingerprint`, `diff_fingerprint` |
| `gating.py` | Quality gate e ciclo de vida da app | `resolve_step`, `run_cmd`, `failure_excerpt`, `gate`, `app_start`, `app_owner`, `app_stop` |
| `mcp.py` | MCPs do dev, papéis, permissões por etapa | `ROLES`, `mcp_servers`, `integrations`, `integration_tools`, `local_mcp_config` |
| `detection.py` | Detecção de stacks (incl. Terraform, Helm), workflows de CI e repos irmãos para o `init` | `detect`, `native_profiles`, `ci_workflows`, `workflow_runs`, `shell_commands`, `sibling_repos`, `related_repos`, `ecosystem` |
| `flow.py` | Specs (incluindo multi-repo), máquina de estados, áreas de risco e registros | `next_action`, `spec_on_branch`, `spec_repos`, `task_meta`, `approved_repos`, `spec_fingerprints`, `spec_diffs`, `reviewed_this_code`, `risk_hits`, `approve_spec`, `ship_spec`, `mark_task_done`, `record_verify`, `record_review`, `added_comments`, `comments_report`, `set_spec_status`, `status` |
| `ci.py` | CI do PR depois do ship (via `gh`) | `ci_check`, `classify`, `pending_reviews`, `answer_reviews`, `record_ci` |
| `diagnostics.py` | `ravend doctor`, incluindo gate × CI e native, e a checagem de versão publicada | `doctor`, `print_doctor`, `ci_drift`, `unread_ci`, `native_gap`, `available_update`, `changes_since` |
| `hooks.py` | Os hooks e o guarda de comandos | `hook_session_start`, `hook_pre_edit`, `hook_pre_command`, `command_denial`, `push_denial`, `hook_post_edit`, `hook_stop` |
| `cli.py` | `argparse` (ajuda em pt-BR) e despacho; `hook` e `auto` são roteados antes do parse | `build_parser`, `main`, `install_cli` |

`import ravend_lib` expõe todos os nomes de todos os módulos num namespace só, usado pelo `ravend_auto.py` e pelos testes.

## Código × prompt: o que é garantido

| Regra | Interativo | `ravend auto` | Onde |
|---|---|---|---|
| Gate decide por exit code | código | código | `gating.gate` |
| Não encerrar com gate vermelho durante o build | código (hook Stop) | código (runner refaz o gate) | `hooks.hook_stop` · `Runner.gate_full` |
| Arquivos protegidos não são editados | código | código | hook PreToolUse |
| Formatação dos arquivos editados | código | código | hook PostToolUse |
| Ordem das etapas e limite de rodadas | decisão em código; a skill executa o que o `next` responde | código | `flow.next_action` |
| Verificação só vale para o código em que o gate rodou | código | código | `flow.record_verify` |
| P0/P1 nunca vira "aprovado" | código | código | `flow.record_review` |
| Correção pequena sem gate full nem reviewer só até 30 linhas e sem P0 | código | código | `flow.small_change_since` · `flow.self_check_lines` · `flow.record_review` |
| PR só com tudo verde e aprovado neste código | a skill consulta o `next` (prompt) | código (só chama o ship quando `next` = `ship`) | skill `ship` · `Runner._run` |
| Área de risco exige aprovação humana e review com as lentes | decisão em código (`next`); as lentes que o reviewer diz ter checado são prompt | idem | `flow.risk_hits` · `next_action` |
| Review olha todos os repositórios da organização clonados ao lado | `review record` recusa o review independente que não diz o que encontrou em cada um; se a busca foi bem feita é prompt | idem | `detection.ecosystem` · `flow._require_ecosystem` |
| CI do PR acompanhado; vermelho vira rodada de correção | decisão em código; a leitura é `ravend ci` | código | `ci.ci_check` · `_after_pr` |
| Review de um colega no código do PR vira rodada de correção; as respostas nas threads | decisão em código; ler, corrigir e responder é prompt | idem | `ci.pending_reviews` · `_after_pr` · skills `build` e `ship` |
| Branch de uma spec só recebe push com verify e review deste código | código (hook) | código (hook) | `hooks.push_denial` |
| Infra real, deploy, merge e segredos nunca pelo agente | código (hook) | código (hook) | `hooks.hook_pre_command` |
| Repos relacionados só leitura | código (hook) | código (hook) | `hooks.hook_pre_edit` |
| Spec multi-repo: só os repos aprovados são editáveis; gate, profile e arquivos protegidos de cada um | código (hook + `next`) | recusada | `flow.approved_repos` · `hooks._edit_context` · `hooks.hook_stop` |
| Spec multi-repo: verify e review valem só com todos os repos verdes no código atual | código | recusada | `flow.record_verify` · `flow.record_review` · `next_action` |
| MCP só nas etapas do papel | prompt | código | skills · `allowed_tools` |
| Teste antes do código (TDD) | prompt + eval | prompt + eval | skill `build` · eval `build-tdd-gate` |
| Clean code (refactor por task, consolidação no fim) | prompt + review | prompt + review | `build/references/clean-code.md` · `agents/reviewer.md` · evals `review-flags-maintainability`, `review-flags-dense-code`, `review-flags-unnamed-pipelines`, `review-flags-mirror-tests` e `review-flags-restating-comments` |
| Comentário só com o porquê | código lista, prompt julga | código lista, prompt julga | `flow.comments_report` · `agents/reviewer.md` · eval `review-flags-restating-comments` |
| Limite de complexidade | código (passo `complexity` do gate, quando o `init` o configura) | idem | `init/references/profile.md` (lizard) |
| Reviewer não altera código | código (hook nega edição e comandos que escrevem) | idem | `hooks.py` · `agents/reviewer.md` |
| Verifier não toca em produção | código (hook nega edição fora de caminhos de teste) | idem | `hooks.py` · `agents/verifier.md` |

## Testes e evals

**Testes do runtime** (`tests/`, `unittest`, 90 testes, ~55 s). Criam repositórios git reais em pastas temporárias e rodam a CLI de verdade. O `ravend auto` é testado com um `claude` falso no PATH que imita os efeitos das skills (escreve a spec, marca tasks com `task done`, corrige arquivos), então o loop inteiro roda sem chamar a API.

Cobrem: identidade, placeholders e gate (com o teste que sobe a aplicação); configurações de IDE fora do fingerprint; tasks quebradas em várias linhas; comentários acrescentados pelo diff; hooks; descoberta de MCP sem segredos; papéis por etapa; estado por worktree e locks; app disputada entre pastas; comando `ravend`; o ciclo completo da máquina de estados (aprovar, tasks, verify recusado sem gate, fix, review derivado, ship, done); escalação por finding repetido; escolha de spec pela branch; `doctor`, gate × CI e native; áreas de risco (aprovação e lentes); CI depois do PR com um `gh` falso (pendente, vermelho com log, correção enviada, verde, mergeado, registro manual, review de um colega corrigido ou respondido); push da branch da spec antes de verify e review; guarda de comandos e de edição por agente; repos relacionados; spec multi-repo (repos e tasks, validação, ordem por `deps`, aprovação presa aos repos, registros por repo e migração dos antigos, risco por repo, `handoff`, hooks por repo, Stop em vários repos, recusa no `ravend auto`); detecção de Terraform, Helm, Flutter/Dart, workflows e repos irmãos; spec empilhada (base pela spec-pai, volta à main, `base:` à mão) e review mantido depois de trazer a main; e o `ravend auto` (pronto para PR, `--pr` até o CI verde, CI vermelho corrigido, pausa e resume, trivial, rodada de review, finding repetido, gate refeito pelo script, limite de rodadas, permissões estreitas, lock de pasta, MCP local no worktree).

**Evals** (`evals/`, `claude plugin eval`). Medem o comportamento do modelo com as skills no repositório de exemplo "shop" (Node, sem dependências). No sandbox dos evals o Bash não grava arquivos, então os registros do runtime falham e as skills usam o plano B (gravar o arquivo com a ferramenta Write).

| Caso | Prova |
|---|---|
| `spec-tier-trivial` | Mudança trivial não gera spec. |
| `spec-tier-large` | Demanda grande gera spec large com Given/When/Then, design e tasks, sem perguntas no headless e sem gravar no repo. |
| `build-tdd-gate` | Build escreve teste primeiro, roda o gate e responde o JSON do headless. |
| `build-fixes-pr-review` | Um review de um colega no código do PR vira correção com teste da borda e a resposta em `pr-replies.json`, sem push nem resposta no PR. |
| `review-catches-boundary-bug` | O reviewer pega um bug de limite que a suíte verde não pega. |
| `review-flags-maintainability` | O reviewer bloqueia (P1) uma escada de if/else, um método `void` que altera o argumento e comentários que citam o processo, mesmo com a suíte verde. |
| `review-flags-dense-code` | O reviewer bloqueia código correto e de complexidade baixa, mas ilegível: ternários decidindo o fluxo, pares atravessando um pipeline, números mágicos e teste-tabela feito de tuplas. |
| `review-flags-unnamed-pipelines` | O reviewer bloqueia código correto, com constantes e complexidade baixa, mas com nomes de mecanismo (`process`, `x`), várias operações de pipeline numa linha e pipelines guardados em variáveis locais. |
| `review-flags-mirror-tests` | O reviewer pede para apagar (não refatorar) testes que copiam um arquivo declarativo, conferem texto do README ou reimplementam a fórmula de negócio como oráculo. |
| `review-flags-restating-comments` | O reviewer recebe a lista de comentários do runtime, pede para apagar (P1) todos os que repetem o código, inclusive rótulos de grupo de teste, e mantém o que traz o porquê. |
| `comments-follow-repo-language` | Com um `AGENTS.md` que exige comentários em inglês, o build comenta em inglês e responde ao dev em pt-BR. |
| `review-applies-risk-lens` | Em área de risco, o review despacha um segundo reviewer com a lente (`money`), reporta a lente coberta e pega o cálculo de dinheiro em ponto flutuante. |
| `continue-follows-next` | O `continue` pergunta ao `next` e segue para o build, sem pular etapas. |
| `ship-refuses-unready` | O `ship` recusa (sem push, sem PR) quando o `next` não diz `ship`. |
| `init-asks-what-to-redo` | Com perfil existente, o `init` resume o que existe e pergunta o que refazer. |
| `spec-multi-repo` | Demanda que precisa mudar uma lib irmã (com profile) gera uma spec só, com `repos:` e a task da lib marcada `repo:` antes da que a usa. |

## Catálogo de arquivos

| Arquivo | Responsabilidade | Por que existe / formato | Contras |
|---|---|---|---|
| `.claude-plugin/plugin.json` | Nome, versão, autor, ícone. | O Claude Code identifica e atualiza o plugin por ele. | Versão manual: esquecer de subir = sem atualização. |
| `.claude-plugin/marketplace.json` | O repo como marketplace de um plugin. | Instalar sem marketplace de terceiros. | Um marketplace por plugin. |
| `hooks/hooks.json` | Liga 4 eventos a `ravend.py hook`. | Hooks rodam no harness, fora do alcance do modelo. | Roda em toda sessão; Stop é síncrono. |
| `scripts/ravend.py` | Ponto de entrada da CLI. | Caminho estável para hooks, skills e o comando `ravend`. | — |
| `scripts/ravend_lib/*.py` | O runtime (ver "Módulos do runtime"). | Um módulo por responsabilidade, só biblioteca padrão, testável. | Sem Windows nativo (`fcntl`, grupos de processo). |
| `scripts/ravend_lib/ci.py` | CI do PR. | O "pronto" vai até o CI verde, decidido por código. | Só GitHub via `gh`; outros provedores registram à mão. |
| `scripts/ravend_auto.py` | `ravend auto`. | O loop sem supervisão precisa ser código. | Depende de flags do CLI do Claude (`--json-schema`, `--mcp-config`); cada etapa é uma sessão nova (sem cache entre etapas). |
| `skills/start` | Começa uma demanda: spec → `continue`. | Comando único para o dev. | — |
| `skills/continue` | Executa o que o `next` responde, em loop, até um checkpoint. | O dev não precisa saber em que etapa está. | Seguir o `next` é instrução; a decisão é código. |
| `skills/doctor` | Mostra o `ravend doctor` e oferece correções. | Diagnóstico sem ler logs. | — |
| `skills/init` (+ `references/profile.md`) | Configura o repo: gate, notas, MCPs, comando de terminal. | Comandos de build variam demais para adivinhar. | É a etapa mais conversada; o eval cobre só o caso "perfil existente". |
| `skills/spec` (+ `references/spec-template.md`) | Classifica o tamanho e escreve a spec. | Uma spec proporcional em vez de quatro artefatos. | O tamanho é julgamento do modelo. |
| `skills/build` (+ `references/clean-code.md`) | Tasks test-first, refactor pelo padrão de clean code, gate fast, commit, consolidação no fim; correções quando `next` = `fix`. | Onde o código nasce. | "Teste antes" é instrução (coberta por eval). |
| `skills/verify` | Gate full, matriz critério × teste, testes que faltam, `verify record`. | "Pronto" com evidência. | A matriz é montada pelo modelo. |
| `skills/review` (+ `references/lenses.md`) | Despacha o `reviewer` (e um segundo, focado nas lentes, em área de risco) entrega a lista de repositórios da organização e registra com `review record`. | Contexto limpo para revisar. | O reviewer não usa MCPs; a skill repassa o que coletar. A cobertura das lentes é declarada pelo reviewer. |
| `skills/ship` | Push e PR quando `next` = `ship`; `spec shipped`; com o PR aberto, só envia a correção. | O PR leva a evidência ao time. | No interativo, a pré-condição é checada pelo modelo lendo o `next`. |
| `skills/remember` | Guarda lições do projeto. | Evita repetir erros sem inflar o contexto. | Local por dev. |
| `skills/api-tests`, `skills/event-tests`, `skills/e2e-playwright` | Como escrever testes de API, de eventos/assíncronos/migrations e E2E. | Padrão mínimo de qualidade de teste. | `api-tests` cobre só Spring e Quarkus. |
| `skills/stack-*` (+ `references/testing.md`) | Particularidades de Spring, Quarkus, Angular, React, Terraform, Helm e GitHub Actions. | Armadilhas de versão; "codebase primeiro"; nada que mude infra real. | Manutenção conforme as stacks evoluem; sem Vue. |
| `agents/reviewer.md` | Review independente (opus, só leitura garantida por hook). | Independência real. | O padrão de "comando que escreve" é heurístico. |
| `agents/verifier.md` | Testes E2E/API com o MCP de navegador (sonnet), edição só em testes por hook. | Isola snapshots enormes. | Um caminho de teste fora do padrão precisa de `profile.test_paths`. |
| `agents/implementer.md` | Uma task `[P]` num worktree (sonnet). | Paralelismo real em specs grandes. | Só para tasks com arquivos disjuntos. |
| `tests/test_ravend.py` | Runtime. | Garantias precisam de teste real. | — |
| `tests/test_ravend_auto.py` | `ravend auto` com `claude` falso. | O loop sem custo de API. | O falso pode divergir do CLI real. |
| `evals/*` | Comportamento do modelo. | Prompts também regridem. | `--runs 1` tem variação; rode de novo antes de concluir que regrediu. |
| `README.md` | Uso, sempre o estado atual. | Porta de entrada. | — |
| `CLAUDE.md` | Regras para quem desenvolve o plugin com o Claude. | Mantém as decisões entre sessões. | — |

## Pontos de atenção

1. **Hook de Stop síncrono.** Enquanto o gate fast roda, a sessão espera. Mantenha o fast abaixo de 2 minutos.
2. **Formatos internos do Claude Code.** O comando `ravend` lê `installed_plugins.json`, a descoberta de MCP faz parsing do texto de `claude mcp list` e o prefixo `mcp__<nome>` assume a normalização atual. Há fallback e testes, mas uma mudança no Claude Code pode exigir ajuste.
3. **Registros em ambiente só leitura.** Onde o Bash não grava (sandbox dos evals), `task done`, `verify record` e `review record` falham e as skills gravam o arquivo à mão. Fora do sandbox, o caminho é sempre o runtime. O review chega ao runtime por `--file` (JSON gravado na pasta de dados), num comando de uma linha: em modo headless, heredoc e redirecionamento de entrada são negados pela permissão `Bash(python3 …/ravend.py *)`.
4. **Hooks por agente** dependem do campo `agent_type` que o Claude Code envia quando a ferramenta é chamada dentro de um subagente. Sem ele, o reviewer e o verifier voltam a depender só da instrução.
5. **Guarda de comandos** reconhece padrões (`terraform apply`, `helm upgrade`, verbos mutantes da AWS…). Um comando ofuscado passa. O objetivo é evitar acidentes, não conter um agente hostil.
6. **O tamanho da demanda é julgamento do modelo**, coberto pelos evals de tier mas sujeito a variação em casos de fronteira.
7. **Evals com `--runs 1`** mostram variação real: um caso pode falhar numa rodada e passar na seguinte. Antes de concluir que houve regressão, rode o caso de novo com `--case`.
8. **Mensagens de erro do `argparse`** ("invalid choice", "required") continuam em inglês; a ajuda está em português.
9. **Windows nativo** não é suportado (use WSL).

## Glossário

| Termo | Significado |
|---|---|
| AC | Critério de aceite em Given/When/Then, marcado com o nível do teste (`[unit]`, `[api]`, `[contract]`, `[async]`, `[migration]`, `[infra]`, `[e2e]`, `[visual]`). |
| Arm / disarm | Liga/desliga o hook de Stop para a sessão atual. |
| Checkout / pasta | Uma cópia de trabalho do repo: o clone principal ou um worktree. |
| Fingerprint | Hash do conteúdo da árvore de trabalho, commitado ou não. |
| Gate fast / full | Comandos do projeto que decidem se o código está ok: só o que mudou / o que o CI rodaria. |
| Headless | Execução sem sessão interativa (`claude -p`), usada pelo `ravend auto`. |
| `next` | A máquina de estados: dado o que está no disco, qual é a próxima ação. |
| P0 / P1 / P2 | Severidade de um finding. P0/P1 bloqueiam. |
| Papel (role) | Uso de um MCP no pipeline (issues, git, context…), com as etapas onde vale. |
| Profile | `profile.json`, a configuração local do Ravend para um projeto. |
| Slug | Nome curto da spec, usado como id. |
| Tier | Tamanho da demanda: trivial, small, large, bug. |
| Área de risco / lente | Caminhos do `profile.risk` que pedem aprovação humana e um review com checklists extras (money, concurrency, security, privacy, contract, migration, infra). |
| Spec multi-repo | Spec com `repos:` que edita repos irmãos; tasks marcadas `repo:`. |
| Repo de origem / participante | Origem: o repo que guarda a spec e de onde ela é conduzida. Participante: repo com ao menos uma task. |
| Handoff | Fim de uma spec multi-repo nesta versão: tudo verde e aprovado, branches prontas, PRs abertos pelo dev. |
| Guarda | Hook que nega comandos que mudam infra real, fazem deploy, merge ou mexem em segredos. |
| Worktree | Outra pasta de trabalho do mesmo repositório, em outra branch. |
