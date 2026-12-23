# Changelog

Uma linha por mudança, da versão mais nova para a mais antiga. É o que o aviso de atualização mostra; os detalhes ficam na descrição de cada PR.

## 0.6.23
- CI do PR: logo depois do push, enquanto o GitHub ainda não criou os checks, o Ravend espera em vez de dizer "CI verde". Um PR que continua sem checks depois de 2 minutos é tratado como repositório sem CI, e a mensagem diz isso.

## 0.6.22
- O Ravend considera todos os repositórios da organização clonados ao lado deste, declarados como relacionados ou não: a sessão já começa sabendo quais são e quem usa este aqui.
- Review: procura em cada um deles quem depende do que a mudança altera (não só contratos), e o registro é recusado se algum ficar de fora.
- Spec: diz quem mais é afetado pela mudança, em qualquer tamanho de spec.

## 0.6.21
- Uma edição feita no mesmo segundo do commit, sem mudar o tamanho do arquivo, não passa mais despercebida: gate, verificação e review antigos não valem para o código novo.
- Duas specs independentes que trouxeram a mesma `origin/main` não são mais tratadas como empilhadas quando a `main` local está atrasada; o PR sai contra a branch certa.
- Review e build: o diff entregue ao reviewer começa no mesmo ponto que o gate usa, sem arquivos que vieram da `main`.
- Num clone sem a branch base local, o gate volta a ver os commits da branch (usa a cópia do `origin`).

## 0.6.20
- Trazer a `origin/main` para a branch sem atualizar a `main` local não faz mais o gate, o review e a lista de comentários contarem as mudanças da `main` como da spec: a mudança começa na base mais nova entre a `main` local e a do `origin`. O review aprovado continua valendo, também nos repositórios de uma spec multi-repo.

## 0.6.19
- Spec: um repositório que só consome uma versão publicada de outro (lib no Maven, npm ou pub) não entra na mesma spec; a mudança da lib tem a própria spec e PR, e a do consumidor depende da release.

## 0.6.18
- Review: o registro vale para o código entregue ao reviewer; uma correção aplicada antes de registrar não apaga os achados e passa pela conferência da correção.
- Ship: a descrição de um PR já aberto é atualizada pela API do GitHub e conferida depois (o `gh pr edit` às vezes termina sem mudar nada).
- Quarkus: `Guard` da SmallRye montado em código precisa de nome, senão o `resetAll()` dos testes não fecha o circuito dele.
- Testes: um valor que vem de outro lugar (trace id, id de correlação, identidade de quem chama) é provado com uma entrada conhecida e o valor exato, não só o formato.

## 0.6.17
- Spec: num contrato (API, evento, schema), lista cada conceito compartilhado com outro serviço (formato de id, enums e códigos, endereço, erro, dono de cada número) e confere contra os contratos dos outros repositórios (main e PRs abertos), o que as libs compartilhadas respondem e a arquitetura; divergência ou falta de definição vira observação na spec e no PR, sem bloquear.
- Review: a lente de contrato e o reviewer conferem esses conceitos contra os outros serviços sempre que o diff mexe num contrato, com ou sem área de risco no perfil.

## 0.6.16
- Quarkus: filtro que lê as anotações do método do recurso chama `getResourceMethod()` no próprio corpo (senão elas somem no native), autorização fecha por padrão, `HttpClient` do JDK fixado em HTTP/1.1, `@Singleton` para bean com método `final`, recusa de entrada não confiável em DEBUG; snippets de IT de startup, de regra ArchUnit do filtro e de checagem de config sobre o `SmallRyeConfig` real.
- Testes com recurso compartilhado (banco, fila, identidade falsa) limpam o estado num `@BeforeEach` e esperam com limite.
- Review: confere cada regra de negócio da história, pergunta se algum teste falha sem a linha que protege, recusa teste que copia o framework em vez de rodá-lo e cobra IT do que só funciona ligado (checagem de subida, filtro, registro).
- Lentes: autorização que fecha por padrão, detecção de build do framework (native) conferida contra o gatilho documentado, janelas de tempo que não atrasam umas às outras e pausa só do que depende da dependência fora.
- Clean code: `Optional` só como retorno; o porquê de um membro vai no doc comment dele, não num `//`.

## 0.6.15
- Spec empilhada: uma spec começada da branch de outra spec ainda aberta é comparada com essa branch (gate full, review, comentários e base do PR), sem configurar nada. Volta para a main quando a spec-pai termina ou a branch dela sai do origin depois do PR. `base: <branch>` no frontmatter escolhe à mão.
- Trazer a main para a branch (merge ou rebase) não pede outro review quando o diff da spec é o mesmo; só o gate full roda de novo, no código combinado.
- `detect` reconhece apps e pacotes Flutter/Dart pelo `pubspec.yaml` (com os sinais `fvm`, testes e `build_runner`) e não toma mais o `android/` do app por um módulo Gradle.
- `doctor`: a checagem de ferramenta instalada pula `VAR=valor` no começo do passo e não acusa `for`, `cd`, `[` e outros comandos do shell.

## 0.6.14
- `doctor`, gate × CI: segue os workflows reutilizáveis que o CI chama (deste repositório ou de um repositório clonado ao lado) e confere só os jobs que rodam para quem chama; quando não consegue ler um deles, avisa em vez de dizer que está tudo coberto.
- `doctor`, gate × CI: para de tomar heredoc, funções do próprio script, `case`, `(( ))`, `defaults.run`, mensagens entre aspas, `--version` e etapas de publicação do Maven (`deploy`, `help:evaluate`, `versions:set`) por comandos do CI. Um workflow só `workflow_call` não conta mais como o CI do repositório.
- `doctor`, gate × CI: `fvm flutter …`, `docker run <imagem> …` e um passo do gate que roda um script (`bash <arquivo>`) contam como o comando que executam.
- `doctor`, native: acha o perfil native pelo que ele liga (`quarkus.native.enabled`, `quarkus.package.type=native`) ou pelo id, qualquer que seja o nome (ex.: `native-it`), e mostra o perfil no aviso.

## 0.6.13
- Correção pequena: o gate fast roda sobre tudo o que mudou desde a última verificação, commitado ou não. Antes, depois do commit ele não achava arquivo alterado e a correção voltava como vermelha.

## 0.6.12
- Correção pequena (até 30 linhas desde o último gate full e o último review, sem P0): passa só pelo gate fast, e o próprio Claude confere se os P0/P1 foram resolvidos, sem chamar o reviewer. Uma correção de P0 ou maior faz o caminho inteiro.

## 0.6.11
- PR: um review de um colega (pedindo mudança ou comentando) sobre o código do PR vira uma rodada de correção. O build corrige cada comentário, o código passa de novo por verify e review, e o ship envia e responde nas threads. Se a resposta não muda código, você responde e roda `ravend ci <slug> --answered`.
- `git push` na branch de uma spec só passa quando o código, como está, foi verificado e revisado. Uma correção feita à mão para um comentário do PR não chega mais ao PR sem review.

## 0.6.10
- Comentários: o build e o review recebem do Ravend a lista de todo comentário que a mudança acrescenta; o build apaga e o review bloqueia (P1) cada um que só repete o código ou o nome, inclusive `@return`/`@throws` e rótulos de grupo de teste.

## 0.6.9
- Gate fast: em Quarkus/Spring, quando o código principal muda, roda também o menor teste que sobe a aplicação (um bean com dependência faltando só falha no boot).
- Configurações de IDE (`.idea/`, `.vscode/`) não invalidam mais o verify e o review, nem entram nas áreas de risco.
- Spec: uma task quebrada em várias linhas mantém os arquivos e as dependências.
- Doctor: avisa quando o projeto tem perfil native e nem o gate full nem o CI constroem a imagem native.

## 0.6.8
- Spec: proteção (rate limit, bloqueio) que a história e a arquitetura não pedem vira pergunta ao time, e todo teste que a arquitetura exige vira critério de aceite.
- Review: lente de segurança cobra rastro de reações defensivas, limite de tamanho do corpo, verificação pelo `kid` e validade derivada que não passa da sessão.
- Review e testes de API: limites testados no valor exato (máximo passa, máximo+1 falha), fixtures que não escondem a ordem de uma consulta e nada que dependa do relógio real andar.
- Quarkus: Bean Validation no corpo, header do app checado num filtro antes do corpo, `max-body-size` nos endpoints públicos, transação aberta no caso de uso e relógio de teste parado.

## 0.6.7
- Clean code: interface continua certa quando as implementações têm comportamento diferente (porta e adaptador, estratégia, dublê de teste, contrato do framework); vira um record só quando as implementações apenas carregam dados.

## 0.6.6
- Testes provam comportamento ou regras: nada de copiar o contrato/config num teste, conferir texto de documentação ou reimplementar regra de negócio no teste.
- O review pede para apagar esses testes (em vez de refatorá-los) e cobra evidência para o que o README afirma sobre comandos e ferramentas.
- Clean code: um record no lugar de interface + implementações, nomes distintos para entrada e recursão, sem Javadoc que repete o nome.
- Contratos de API: campos de request com limite no schema desde a v1, e `Retry-After` em toda resposta 429/503.

## 0.6.5
- Aviso de atualização: ao abrir uma sessão (e no `ravend doctor`), o Ravend compara a versão instalada com a publicada e mostra o que mudou.

## 0.6.4
- Clean code: métodos com o nome do que devolvem, não do mecanismo (`process`, `childrenOf`).
- Clean code: uma operação de pipeline por linha, linha em branco depois de todo bloco com chaves, um tipo por arquivo.
- Clean code: pipeline guardado em variável local vira método com nome.

## 0.6.3
- O CLI do Ravend é chamado pelo caminho literal, sem variável de shell: nada de chamadas negadas em modo headless.

## 0.6.2
- Spec multi-repo: quando um repo sai da branch da spec, o `next` pede o `git switch` em vez de um novo verify.
- O review é registrado por arquivo (`--file`) e funciona em modo headless.
- O reviewer aponta todas as ocorrências de um padrão de uma vez.

## 0.6.1
- Legibilidade antes de métrica: teste dos 30 segundos, lambda conta como aninhamento, sem números mágicos nem pares como dado.

## 0.6.0
- Clean code no build (etapa de refactor e consolidação no fim) e no review (manutenibilidade bloqueia).
- Comentários, identificadores e commits seguem a regra de idioma do repositório; a conversa continua em pt-BR.

## 0.5.1
- A conversa é sempre em pt-BR, mesmo com demanda e código em inglês.

## 0.5.0
- Spec multi-repo: uma demanda implementada em vários repositórios.
