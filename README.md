<div align="center">
<img src="./imgs/ravend-logo.png" alt="Ravend" width="160" />

# Ravend

**Da demanda ao PR, com testes e quality gate que o Claude não consegue pular.**
</div>

Ravend é um plugin do [Claude Code](https://claude.com/claude-code). Você descreve o que quer (em texto ou por uma issue do Jira, GitHub ou Taiga) e ele conduz o trabalho até o PR com o CI verde:

```
spec ──▶ build (teste primeiro) ──▶ verify ──▶ review ──▶ PR ──▶ CI verde
```

No dia a dia você usa **três comandos**:

| Comando | Para quê |
|---|---|
| `/ravend:start <demanda>` | Começar algo novo. |
| `/ravend:continue` | Continuar de onde parou. O Ravend sabe qual é o próximo passo. |
| `/ravend:doctor` | Descobrir por que algo não está funcionando. |

O resto (as etapas, o gate, o tamanho da demanda) você vê acontecer. Não precisa decorar.

---

## Sumário
- [Começando (5 minutos)](#começando-5-minutos)
- [Os três comandos do dia a dia](#os-três-comandos-do-dia-a-dia)
- [Exemplos](#exemplos)
- [Quando o Ravend te pergunta algo](#quando-o-ravend-te-pergunta-algo)
- [Como ele decide o próximo passo](#como-ele-decide-o-próximo-passo)
- [Áreas de risco e infraestrutura](#áreas-de-risco-e-infraestrutura)
- [Uma demanda em vários repositórios](#uma-demanda-em-vários-repositórios)
- [Usando os seus MCPs](#usando-os-seus-mcps)
- [Todos os comandos](#todos-os-comandos)
- [Quality gate](#quality-gate)
- [Modo sem supervisão: `ravend auto`](#modo-sem-supervisão-ravend-auto)
- [Comando `ravend` no terminal](#comando-ravend-no-terminal)
- [Referência](#referência)

---

## Começando (5 minutos)

**Requisitos:** Claude Code 2.1+, `git`, Python 3.8+ e, para abrir PRs, o `gh` autenticado (`gh auth login`) ou um MCP de git.

**1. Instale o plugin** (uma vez por máquina) e reinicie a sessão do Claude Code:
```text
/plugin install ravend --marketplace ferreiravpl/ravend
```
Quando sair uma versão nova, o Ravend avisa ao abrir a sessão (e no `ravend doctor`) com uma linha por mudança. Para atualizar, rode no terminal `claude plugin marketplace update ravend && claude plugin update ravend@ravend` e reinicie o Claude Code. O histórico fica em [CHANGELOG.md](CHANGELOG.md).

**2. Configure o repositório** (uma vez por repositório, em cada máquina). Abra o Claude Code na pasta do projeto e rode:
```text
/ravend:init
```
O `init` pergunta antes de cada passo e:
- lê o projeto (pom.xml, package.json, Terraform, Helm, os workflows do CI…) e descobre os comandos de build, teste e lint;
- pergunta quais partes do código são **áreas de risco** (pagamento, auth, migrations, infra…) e quais repositórios vizinhos ele pode consultar;
- lista os **MCPs que você já tem** e pergunta quais usar em cada etapa (veja [Usando os seus MCPs](#usando-os-seus-mcps));
- oferece instalar o comando `ravend` no terminal;
- termina rodando o `doctor` e mostra o que ainda falta.

**Nada é gravado no repositório**: a configuração fica em `~/.ravend/`, na sua máquina. Para refazer qualquer parte depois, rode `/ravend:init` de novo; ele pergunta o que você quer refazer.

**3. Peça algo:**
```text
/ravend:start Adicionar paginação em GET /products e na listagem do front
```

## Os três comandos do dia a dia

### `/ravend:start <demanda>`
Começa uma demanda nova e conduz até o PR. Aceita texto livre, chave do Jira (`PROJ-123`) ou issue do GitHub (`#45` ou a URL).

O que acontece:
1. Escreve uma **spec**: critérios de aceite testáveis e uma lista de tasks, do tamanho da demanda.
2. Se a demanda for grande, **para e pede sua aprovação** da spec.
3. Implementa task por task, **teste primeiro**, refatora seguindo clean code (KISS, DRY, YAGNI), roda o quality gate e faz um commit por task. No fim, consolida o que se repetiu entre as tasks.
4. **Verifica**: roda a suíte completa e confere se cada critério tem um teste que passa.
5. Faz um **review** com um agente que não viu a implementação.
6. Se o review ou a verificação apontarem problemas, corrige e verifica de novo (no máximo 2 rodadas). Uma correção pequena (até 30 linhas, sem P0) passa só pelo gate fast e por uma conferência do próprio Claude, sem gate full nem reviewer.
7. **Pergunta se pode abrir o PR.**
8. Acompanha o **CI do PR** e os reviews do time. Se o CI ficar vermelho ou um colega comentar o código, corrige, verifica, revisa, envia de novo e responde nas threads. Quando fica verde, avisa: **o merge é seu**.

### `/ravend:continue`
Retoma o trabalho de onde parou: depois de fechar a sessão, de um `/clear`, ou quando você não lembra em que etapa estava. O Ravend olha o estado da spec (tasks, último gate, última verificação, último review) e executa o próximo passo.

Se houver mais de uma spec em andamento, ele usa a da branch atual ou pergunta qual. Para escolher direto: `/ravend:continue <slug>` (o slug é o nome curto da spec, mostrado quando ela é criada).

### `/ravend:doctor`
Confere Python, git, o perfil do projeto, se os comandos do gate existem, se os MCPs escolhidos estão conectados, o `gh` e o comando de terminal. Para cada problema, diz o que fazer. Também existe no terminal: `ravend doctor`.

## Exemplos

Digitados **dentro do Claude Code**.

**Uma correção pequena**
```text
/ravend:start Trocar o texto do botão "Salvar" para "Salvar alterações" na tela de perfil
```
É trivial: sem spec. Ele faz a mudança, roda o gate e pergunta se pode abrir o PR.

**Uma feature**
```text
/ravend:start Permitir filtrar produtos por categoria na API e na tela de listagem
```
Spec, build test-first, verificação e review. Se for grande (vários módulos, contrato novo de API ou banco), para antes de implementar para você aprovar a spec.

**Um bug**
```text
/ravend:start Bug: o total do carrinho fica negativo quando o cupom é maior que o valor dos itens
```
Primeiro escreve um teste que reproduz o bug e confirma que ele falha. Só depois corrige.

**A partir do tracker ou de uma história escrita**
```text
/ravend:start PROJ-123
/ravend:start #45
/ravend:start https://tree.taiga.io/project/minha-org/us/123
/ravend:start docs/historias/filtro-por-categoria.md
```

**Fechou a sessão no meio**
```text
/ravend:continue
```
Ele mostra onde parou (por exemplo, "Implementar T3 (2/5 prontas)") e segue.

## Quando o Ravend te pergunta algo

| Momento | Por quê |
|---|---|
| **Dúvida de regra de negócio** | Se algo na demanda muda o resultado e não dá para deduzir do código, ele pergunta em vez de inventar. |
| **Aprovar a spec** | Em demandas grandes e em qualquer demanda que toque uma área de risco. Nas outras ele segue sozinho. |
| **Abrir o PR** | Sempre. Push e PR são visíveis para o time. O merge, ele nunca faz. |
| **Quando não consegue avançar** | Depois de 2 rodadas de correção sem resolver, ou se o review apontar o mesmo problema de novo, ele para e te mostra o que tentou. |

## Como ele decide o próximo passo

Quem decide é código, não o modelo. O comando `ravend next` lê o que está gravado e responde uma ação:

| Situação | Próximo passo |
|---|---|
| Spec grande, que toca área de risco ou que edita vários repositórios, ainda não aprovada (ou cujos repositórios mudaram desde a aprovação) | Pedir sua aprovação |
| Spec com pergunta em aberto | Perguntar a você |
| Tem task pendente | Implementar a próxima task |
| Tasks prontas, mas o código ainda não foi verificado (ou mudou desde a verificação) | Verificar |
| Gate vermelho ou critério sem teste | Corrigir e verificar de novo |
| Verificado, mas sem review deste código | Review (com as lentes da área de risco, se houver) |
| Review com problema P0/P1 | Corrigir e verificar de novo |
| Tudo verde e aprovado neste código | Abrir o PR (com sua autorização) — numa spec de vários repositórios, entregar as branches prontas para você abrir os PRs |
| PR aberto | Acompanhar o CI do PR |
| CI vermelho | Corrigir, verificar, revisar e enviar de novo |
| Review de um colega (pedindo mudança ou comentando) sobre o código do PR | Corrigir, verificar, revisar, enviar e responder nas threads. Se a resposta não muda código, você responde e roda `ravend ci <slug> --answered` |
| CI verde | Avisar que o merge é seu |

"Este código" quer dizer exatamente o conteúdo atual dos arquivos: se qualquer coisa mudar depois de uma verificação ou review, ela deixa de valer e o passo é refeito. Trazer a main para a branch (merge) refaz só a verificação; o review continua valendo se o diff da spec é o mesmo.

**Spec empilhada:** uma spec começada da branch de outra spec ainda aberta é comparada com essa branch, e o PR sai com ela como base, sem você configurar nada. Quando o PR da spec-pai é mergeado, a base volta a ser a main. Para outra branch, escreva `base: <branch>` no começo da spec.

A exceção é a **correção pequena**: até 30 linhas (somadas desde o último gate full e desde o último review de um reviewer), depois de uma verificação verde e de um review sem P0. Ela passa só pelo gate fast, e o próprio Claude confere se os P0/P1 foram resolvidos, sem chamar o reviewer. Uma correção de P0 ou maior que isso faz o caminho inteiro. O CI do PR continua rodando tudo.

O tamanho da demanda também é decidido no começo, na spec:

| Tamanho | Exemplo | O que muda |
|---|---|---|
| **trivial** | Corrigir um texto, ajustar um valor padrão (até ~2 arquivos) | Sem spec. Direto para o código. |
| **small** | Novo filtro num endpoint existente | Spec curta. Segue sem pedir aprovação. |
| **large** | Feature front + back, endpoint ou tabela nova, migração | Spec completa com design. Pede sua aprovação antes de codar. |
| **bug** | "O total fica negativo quando…" | Escreve primeiro o teste que reproduz o bug. |

Discordou? Force o tamanho com `/ravend:spec --tier large <demanda>` e depois `/ravend:continue`.

## Áreas de risco e infraestrutura

**Áreas de risco.** No `/ravend:init` você marca as partes do código em que um erro custa caro: pagamento, autenticação, dados pessoais, migrations, contratos entre serviços, infra. A partir daí, qualquer demanda que toque nelas, mesmo pequena:
- para para você aprovar a spec;
- ganha um segundo revisor, focado nos riscos daquela área: dinheiro, concorrência, segurança, privacidade, contrato, migration ou infra.

**O Ravend nunca muda o mundo real.** Os hooks bloqueiam, em qualquer etapa:

| Bloqueado | Por quê |
|---|---|
| `terraform apply/destroy/import`, `state rm/mv` | Infra só muda pelo PR e pelo CI. `plan`, `validate` e `test` são livres. |
| `helm install/upgrade`, `kubectl apply/delete/scale…` | Deploy é do CI. `get`, `describe` e `logs` são livres. |
| Chamadas AWS que criam, alteram ou apagam (CLI ou MCP) | `describe`, `list` e `get` são livres. |
| `gh pr merge`, `gh secret set`, `gh workflow run`, `docker push` | Merge, segredos e publicação são seus ou do CI. |

Para uma sessão em que você realmente precisa disso: `RAVEND_GUARD=off`. O guarda protege contra acidentes; ele não é uma sandbox.

**Também é garantido por hook:** a branch de uma spec só recebe `git push` quando o código, como está, passou pela verificação e pelo review (uma correção feita à mão para um comentário do PR também passa); o revisor não edita nada, o verificador só escreve testes, e os repositórios relacionados (libs e contratos que este repo consome) são só leitura, exceto os que uma spec de vários repositórios aprovada por você inclui.

## Uma demanda em vários repositórios

Em microsserviços, uma demanda costuma atravessar repositórios: o contrato compartilhado, o serviço que publica e o que consome. O Ravend trata isso como **uma spec só**.

- **Quando acontece:** a spec percebe que a demanda precisa mudar um repositório vizinho (na mesma pasta) que já passou pelo `/ravend:init`. Ela lista os repositórios (`repos: ../contratos, ../consumidor`) e cada task diz em qual roda, na ordem das dependências (o contrato antes de quem usa).
- **O que você faz:** abre o Claude no repositório onde a demanda começa e aprova a spec (sempre, qualquer tamanho). Se o Claude pedir, adicione os outros repositórios à sessão com `/add-dir <caminho>`.
- **O que é garantido:** cada repositório usa o próprio gate, formatter e arquivos protegidos, na mesma branch; só os repositórios aprovados podem ser editados (incluir outro faz a spec voltar para a sua aprovação); a verificação e o review só valem com todos verdes no código atual de cada um; o review lê todos os diffs juntos e checa se cada repositório pode ir para produção sozinho, em qualquer ordem.
- **Conceitos compartilhados:** quando a demanda mexe num contrato (API, evento, schema), a spec confere cada conceito que outro serviço também usa (formato de id, códigos, endereço, erro, quem é dono de cada número) contra os contratos dos repositórios relacionados, inclusive PRs abertos, e contra o que as libs compartilhadas respondem. Cada divergência vira uma observação na spec e no PR, sem bloquear; o review confere de novo.
- **Artefato publicado:** um repositório que só consome uma versão publicada do outro (uma lib no Maven, npm ou pub) não entra na mesma spec. A lib tem a própria spec e o próprio PR; a spec de quem consome diz de qual release depende e só sobe a versão depois que ela sai.
- **Nesta versão:** quando tudo está pronto, o Ravend entrega as branches e você abre os PRs; feche a spec com `ravend spec done <slug>`. O `ravend auto` não conduz specs de vários repositórios, e a spec só é retomada a partir do repositório onde começou.

## Usando os seus MCPs

O Ravend usa as ferramentas que **você** já tem. No `/ravend:init`, ele lista os seus servidores MCP (os seus, os do projeto, os de plugins e os conectores do claude.ai) e pergunta, papel por papel, quais entram no fluxo:

```text
Você tem um MCP de contexto do código? Selecione os que o Ravend deve usar ao explorar e revisar.
  [x] serena        busca semântica e navegação por símbolos
  [ ] Nenhum
```

Ele só pergunta sobre papéis para os quais você tem algum MCP compatível. Para navegador e documentação, se você não tiver nenhum, oferece instalar Playwright e Context7.

| Papel | Para que o Ravend usa | Em quais etapas |
|---|---|---|
| `issues` | Ler o ticket (Jira, Linear, Taiga, GitHub/GitLab issues) | spec |
| `git` | Ler issues, ver checks de CI e comentários, abrir o PR | spec, review, ship |
| `context` | Busca semântica e navegação no código | spec, build, review |
| `docs` | Documentação das bibliotecas na versão que o projeto usa | spec, build |
| `knowledge` | Wiki e decisões internas (Confluence, Notion, Drive) | spec |
| `design` | Telas e tokens de design (Figma) | spec, build, verify |
| `browser` | Explorar a tela para escrever testes E2E | verify |
| `api` | Chamar e testar a API | verify |
| `database` | Consultar o schema e os dados reais (só leitura) | spec, build, verify |
| `observability` | Erros, logs e métricas para investigar bugs (Sentry, Datadog) | spec, verify |
| `cloud` | Consultar a conta de nuvem (AWS), só leitura | spec, build, verify |

A escolha fica no seu `profile.json`, então cada dev do time pode usar MCPs diferentes no mesmo repositório. Para mudar, rode `/ravend:init` e escolha "integrações MCP". No terminal: `ravend mcp` lista todos os seus MCPs (sem mostrar tokens) e `ravend integrations` mostra os escolhidos.

## Todos os comandos

Os três do dia a dia chamam as etapas abaixo na ordem certa. Você pode chamar uma etapa direto quando quiser controle fino; cada uma também aparece com descrição no menu `/ravend:`.

| Comando | O que faz | Exemplo |
|---|---|---|
| `/ravend:start` | Começa uma demanda e conduz até o PR. | `/ravend:start PROJ-123` |
| `/ravend:continue` | Executa o próximo passo da spec em andamento, até precisar de você. | `/ravend:continue` |
| `/ravend:doctor` | Diagnostica a configuração e diz o que falta. | `/ravend:doctor` |
| `/ravend:init` | Configura o repositório na sua máquina. Rodando de novo, pergunta o que refazer. | `/ravend:init` |
| `/ravend:spec` | Só planeja: escreve a spec, sem implementar. Aceita `--tier` para forçar o tamanho. | `/ravend:spec #45` |
| `/ravend:build` | Implementa as tasks (teste primeiro, refactor, gate, commit). Se a verificação, o review ou um colega no PR apontaram problemas, corrige; o Ravend sabe o que falhou. Para algo trivial, aceita a descrição sem spec. | `/ravend:build filtro-categoria` |
| `/ravend:verify` | Roda a suíte completa, monta a matriz critério → teste e escreve os testes de API/E2E que faltam. Não mexe em código de produção. | `/ravend:verify filtro-categoria` |
| `/ravend:review` | Review por um agente que não viu a implementação. Findings P0/P1/P2 com arquivo, linha e cenário de falha. | `/ravend:review filtro-categoria` |
| `/ravend:ship` | Abre o PR (ou envia uma correção para o PR aberto). Recusa se o gate não estiver verde neste código ou se o review não estiver aprovado. Sempre pede confirmação. | `/ravend:ship filtro-categoria` |
| `/ravend:remember` | Guarda uma lição específica do projeto, para não repetir o erro. Aparece no início de cada sessão. | `/ravend:remember Nunca usar LocalDateTime nos DTOs; o padrão é OffsetDateTime` |

Carregadas automaticamente quando o assunto aparece (você não chama): `stack-spring`, `stack-quarkus`, `stack-angular`, `stack-react`, `stack-terraform`, `stack-helm`, `stack-github-actions`, `api-tests`, `event-tests` e `e2e-playwright`.

## Quality gate

O gate é a lista de comandos que **o seu projeto já usa** para dizer se o código está ok: compilar, testes, lint. O Ravend só considera algo pronto quando esses comandos terminam com sucesso. Quem decide é o exit code, não a opinião do modelo.

| Gate | O que roda | Quando |
|---|---|---|
| **fast** | Compilação + testes ligados aos arquivos alterados + lint desses arquivos. Em Quarkus/Spring, quando o código principal muda, roda também um teste que sobe a aplicação. Deve levar menos de 2 minutos. | Depois de cada task. Também quando o Claude tenta encerrar durante um build com o código mudado. |
| **full** | O que o CI rodaria: build completo, todos os testes, lint, integração e E2E. | Na verificação e antes do PR. |

O `ravend doctor` avisa quando o CI roda algo que o gate full não roda (por exemplo, o build native), para o vermelho não aparecer só no PR. Também avisa quando o projeto tem perfil native e ninguém (nem o gate, nem o CI) constrói a imagem native.

Você normalmente não roda o gate na mão. Se quiser: `/ravend:verify <slug>` dentro do Claude Code, ou `ravend gate full` no terminal (`ravend gate full --dry-run` só mostra os comandos).

**De onde vêm os comandos:** o `/ravend:init` descobre e grava em `~/.ravend/projects/<projeto>/profile.json`. Exemplo de um projeto Spring com Maven:

```json
"gate": {
  "fast": [
    {"name": "compile", "run": "./mvnw -q test-compile", "when": ["*.java"]},
    {"name": "unit", "run": "./mvnw -q surefire:test -Dtest={java_tests} -Dsurefire.failIfNoSpecifiedTests=false", "when": ["*.java"]}
  ],
  "full": [
    {"name": "verify", "run": "./mvnw -q verify", "timeout": 1800}
  ]
}
```
Exemplos completos para Spring, Quarkus, Angular e React: [`skills/init/references/profile.md`](skills/init/references/profile.md).

**Desligar temporariamente:** `RAVEND_GATE=off` desliga a checagem ao encerrar; `RAVEND_FORMAT=off` desliga a formatação automática.

## Modo sem supervisão: `ravend auto`

Faz o mesmo pipeline do `/ravend:start` **pelo terminal**, sem sessão aberta. Serve para deixar rodando enquanto você faz outra coisa, rodar várias demandas em paralelo ou rodar em CI.

O trabalho acontece sempre numa **pasta separada** (um git worktree ao lado do repositório, `../meu-repo-<slug>`, na branch da feature). A sua pasta fica livre e cada demanda tem a sua.

O próximo passo é decidido pelo mesmo `ravend next` do `/ravend:continue`, e o gate full é rodado pelo próprio script. Se o modelo disser que está verde e não estiver, o script percebe.

```bash
ravend auto "Adicionar filtro por categoria em GET /products"   # para quando estiver pronto para PR
ravend auto PROJ-123 --pr                                        # abre o PR e acompanha o CI
ravend auto "#45" --no-pause --pr                                # sem pausa para aprovar spec grande
ravend auto --resume filtro-categoria --pr                       # continua uma spec que você aprovou
```

Duas demandas em paralelo:
```bash
ravend auto "#45" > ravend-45.log 2>&1 &
ravend auto "#46" > ravend-46.log 2>&1 &
```
Se o gate precisar subir a aplicação, as execuções se revezam para não disputar a mesma porta.

| Opção | Para que serve |
|---|---|
| `--pr` | Abrir o PR e acompanhar o CI (corrige se ficar vermelho). Sem ela, para quando estiver pronto para PR. |
| `--no-pause` | Não parar para você aprovar uma spec grande. |
| `--resume <slug>` | Continuar uma spec que já existe. |
| `--budget-usd X` | Gasto máximo em dólares por chamada ao Claude. |
| `--model <modelo>` | Modelo usado em todas as etapas. |
| `--permission-mode <modo>` | Padrão `acceptEdits`: libera edição de arquivos, git, os comandos do seu gate e os seus MCPs (cada um só nas etapas do papel dele). Use `bypassPermissions` só em container/sandbox. |

| Saída | Significado | O que fazer |
|---|---|---|
| `0` | Terminou, ou parou de propósito (spec para aprovar, pronto para PR, CI verde esperando o merge). | Ler a última linha. |
| `1` | Erro inesperado. | Ver os logs. |
| `2` | Falta configuração (sem `/ravend:init`, spec não existe, pasta ocupada). | Ler a mensagem; `ravend doctor` ajuda. |
| `3` | Precisa de você (pergunta em aberto, correção que não converge, etapa bloqueada). | Abrir o Claude Code na pasta do worktree e rodar `/ravend:continue`. |

Logs de cada chamada: `~/.ravend/projects/<projeto>/runs/auto-*`. Em CI, a máquina também precisa do `profile.json`: rode `/ravend:init` lá uma vez ou copie o arquivo.

## Comando `ravend` no terminal

O `/ravend:init` oferece instalar. Para instalar depois, peça ao Claude ("instala o comando ravend") ou rode:
```bash
python3 "$(ls -d ~/.claude/plugins/cache/*/ravend/*/ | sort -V | tail -1)scripts/ravend.py" install-cli
```
Isso cria `~/.local/bin/ravend`, que sempre aponta para a versão instalada do plugin. Se `~/.local/bin` não estiver no `PATH`, a saída mostra a linha para o `.bashrc`/`.zshrc`.

| Comando | O que faz |
|---|---|
| `ravend auto "<demanda>"` | Pipeline sem supervisão (`ravend auto --help`). |
| `ravend next [<slug>]` | Qual é o próximo passo de uma spec e por quê. |
| `ravend status` | Specs em andamento, o próximo passo de cada uma e o último gate. |
| `ravend doctor` | Confere a configuração e diz o que falta. |
| `ravend gate fast\|full [--dry-run]` | Roda o quality gate desta pasta. |
| `ravend mcp` / `ravend integrations` | Seus MCPs / os escolhidos para cada papel. |
| `ravend spec approve <slug>` | Aprova uma spec sem abrir o Claude Code (para depois usar `ravend auto --resume`). |
| `ravend ci <slug> [--wait]` | Lê os checks do CI e os reviews do PR da spec e diz o próximo passo. `--answered`: os reviews pendentes foram respondidos sem mudar código. |

`ravend help` lista também os comandos de registro de estado que as skills usam (`task done`, `verify record`, `review record`, `review comments`), que você raramente vai precisar.

---

## Referência

Detalhes de funcionamento. Não é preciso ler para usar. A arquitetura completa (camadas, fluxo, módulos, o que é garantido por código) está em [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

### Onde ficam os dados

Tudo fica na sua máquina, nunca no repositório. O que o time vê é o PR: o `/ravend:ship` coloca nele o resumo, os critérios de aceite com o teste que prova cada um, o resultado do gate e o veredito do review.

```
~/.ravend/projects/github.com-org-repo/     (ou $RAVEND_HOME/projects/…)
├── profile.json     comandos do gate, formatters, como subir a app, arquivos protegidos, MCPs
├── project.md       notas curtas sobre o projeto, lidas no início de cada sessão
├── knowledge/       lições salvas com /ravend:remember
├── specs/<slug>/    spec.md, verify.md, review-N.md, state.json (registros de aprovação, verificação, review e CI)
├── runs/            logs do gate e do ravend auto
└── state/<pasta>/   último gate e sessão em build, um por clone/worktree
```

O nome da pasta do projeto vem do remote `origin`, então é o mesmo em todos os clones e worktrees. Apagar essa pasta "desinstala" o Ravend daquele repositório.

### Hooks

Inativos em repositórios sem `/ravend:init`.

| Hook | O que faz |
|---|---|
| Início da sessão | Mostra o projeto, as notas, as lições, os MCPs escolhidos e as specs em andamento. |
| Antes de editar | Bloqueia edição dos `protected_paths` (`.env`, chaves, código gerado…) e dos repositórios relacionados; numa spec de vários repositórios, libera só os aprovados e usa os arquivos protegidos de cada um; mantém o revisor só leitura e o verificador só em testes. |
| Antes de um comando | Bloqueia o que muda infra real, faz deploy, merge ou mexe em segredos (veja [Áreas de risco e infraestrutura](#áreas-de-risco-e-infraestrutura)). |
| Depois de editar | Roda o formatter configurado no arquivo editado (o do repositório do arquivo). |
| Ao encerrar | Só durante um build: se o código mudou desde o último gate verde, roda o `gate fast` (de cada repositório da spec que mudou) e não deixa o Claude encerrar com ele vermelho. Depois de 3 bloqueios seguidos, libera e pede sua intervenção. |

### Testes que o Ravend escreve

- **Unit e API:** no repositório, no estilo do projeto, com os padrões das skills de stack.
- **E2E e visual:** arquivos `@playwright/test` no repositório, que rodam no gate e no CI. O MCP de navegador só serve para explorar a tela, dentro de um agente separado.
- **App rodando:** passos do gate com `needs_app` sobem a aplicação (`profile.app`), esperam o healthcheck e derrubam no final.

### Agentes

| Agente | Por que existe |
|---|---|
| `reviewer` (opus) | Review com contexto limpo, sem o viés de quem implementou. Só lê (garantido por hook). Em área de risco, um segundo reviewer olha só as lentes daquela área. |
| `verifier` (sonnet) | Escreve testes de API/E2E que faltam e isola a exploração do navegador. Só edita testes (garantido por hook). |
| `implementer` (sonnet) | Só para tasks independentes marcadas `[P]`, em paralelo, cada uma no seu worktree. |

### Integrações

- **GitHub:** issues via `gh issue view`, PRs via `gh pr create`, CI via `gh pr view`, ou pelo seu MCP de git.
- **Jira:** configure o MCP remoto da Atlassian no Claude Code e use `/ravend:start PROJ-123`. Sem ele, o Ravend pede para você colar o texto da issue.
- **Taiga e outros trackers:** com um MCP do tracker escolhido no papel `issues`, use a URL da história em `/ravend:start`.
- **Worktrees:** MCPs de escopo local ficam registrados no caminho da pasta principal; o `ravend auto` os repassa para o worktree.

### Custo de contexto

Cerca de 2,5k tokens fixos por sessão (as descrições das skills). O conteúdo de cada skill só é carregado quando ela é usada, e o gate devolve só o trecho do erro. Confira com `claude --plugin-dir . plugin details ravend`.

### Limitações conhecidas

- A checagem ao encerrar roda o `gate fast` de forma síncrona. Mantenha o fast abaixo de 2 minutos.
- O paralelismo com `implementer` só vale para tasks que mexem em arquivos diferentes, e não é usado em specs de vários repositórios.
- Spec de vários repositórios: os PRs são abertos por você, o `ravend auto` recusa e a spec é retomada só a partir do repositório onde começou.
- Screenshots de referência do Playwright dependem do SO e do navegador. Gere-as no mesmo ambiente do CI.
- O guarda de comandos reconhece os comandos comuns de Terraform, Helm, kubectl, AWS, gh e docker; ele evita acidentes, mas não é uma sandbox.
- O acompanhamento do CI usa o `gh` (GitHub). Em outro provedor, registre o resultado com `ravend ci <slug> --state pass|fail`.
- Windows nativo não é suportado; use WSL.

### Desenvolvendo o plugin

```bash
claude --plugin-dir .                                   # usa o plugin a partir do checkout
python3 -m unittest discover -s tests                   # testes do runtime e do ravend auto
claude plugin validate . && claude plugin validate skills --strict && claude plugin validate agents
claude plugin eval . --scaffold --trust-plugin --allow-tools Bash Write Edit Agent --runs 1 --ablation none
```

Os evals em [`evals/`](evals/) usam um repositório de exemplo e verificam o tamanho da spec (trivial e large), o build test-first com gate, o review que pega um bug de limite, o review com a lente de uma área de risco, o `continue` seguindo o `next`, o `ship` recusando quando a spec não está pronta e o `init` perguntando o que refazer.

```
.claude-plugin/   plugin.json, marketplace.json
CHANGELOG.md      uma linha por mudança em cada versão (o aviso de atualização mostra)
skills/           start, continue, doctor, init, spec, build, verify, review, ship, remember,
                  api-tests, event-tests, e2e-playwright, stack-*
agents/           reviewer, verifier, implementer
hooks/hooks.json  SessionStart, PreToolUse (edições e comandos), PostToolUse, Stop
scripts/          ravend.py (entrada da CLI) · ravend_lib/ (runtime) · ravend_auto.py (ravend auto)
tests/            testes do runtime e do ravend auto
evals/            cenários de avaliação + repositório de exemplo
docs/             ARCHITECTURE.md
```

## Licença

[MIT](LICENSE)
