# Manual Completo do Marvin — Projeto 42 (Operação Docente v3.0.8)

Guia operacional definitivo para instalar, configurar, operar, auditar, consolidar notas e solucionar problemas do **Marvin (Projeto 42 — v3.0.8)** de forma 100% autônoma nas **4 Unidades Curriculares (`Perfilagem`, `Geof_HC`, `Geof_Amb`, `Geof_Mar`)**.

---

## 1. O que é o Marvin (Projeto 42) e Visão Geral da Arquitetura

O **Marvin** é um tutor socrático avaliativo baseado em máquina de estados determinística (**Python + Streamlit + Gemini**). Ele avalia o **processo de raciocínio técnico-científico** do estudante em vez de aceitar respostas prontas, mantendo rigor físico, mediação com citação direta aos slides da disciplina e sigilo total do gabarito interno.

### 1.1 Estrutura Pedagógica das 6 Etapas

- **Etapas 1 a 5 (Nota acadêmica determinística: 0,00 a 10,00 pontos):**
  - **Processo (8,00 pts):** Etapas 1 a 4, valendo `2,00 pts` cada.
  - **Síntese / Resultado Final (2,00 pts):** Etapa 5, valendo `2,00 pts`.
  - **Modos operacionais (`PROJETO42_MODO`):**
    - `teste_docente`: login livre (`DOCENTE_SIMULACAO`), **10 questões** (`5 etapas × 2 questões × 1,00 pt`), exibe seletor de UC, diagnósticos e notas parciais.
    - `piloto_turma`: login obrigatório por RA da turma autorizada, **10 questões** (`1,00 pt` cada), barra lateral limpa.
    - `producao_real`: login obrigatório por RA, **18 questões** (Etapas 1–4 com `4 × 0,50 pt` + Etapa 5 com `2 × 1,00 pt`), barra lateral limpa.
  - **Pontuação determinística pelo Python (o LLM não escolhe a nota):**
    - Níveis de evidência: `nao_evidenciado` (`0%`), `inicial_com_lacunas` (`40%`), `adequado_com_mediacao` (`75%`), `autonomo_rigoroso` (`100%`).
    - Máximo de **2 tentativas por questão**; a partir da 2ª tentativa (ou pedido de atalho), aplica-se **teto de 75%** (`0,75`) e exige-se `citacao_literal_aluno` validada literalmente no texto do estudante.
    - **Regra `"Não sei"` / `"Pular"`:** curto-circuito determinístico com **zero chamadas à API Gemini**, registra `0,00 pt` na questão, sugere o slide correspondente e avança imediatamente.
    - **Encerramento antecipado (`⏹️ Encerrar Avaliação (Incompleta)`):** preserva a nota parcial já conquistada e encaminha para a Etapa 6 solicitando o motivo da interrupção.
- **Etapa 6 (Avaliação do Aplicativo — 0,00 ponto, obrigatória para finalizar):**
  - Formulário nativo Streamlit (sem consumir tokens Gemini) com avaliação de dispositivo, usabilidade, clareza do Marvin, visualização do material e o campo **obrigatório** *"O que podemos melhorar no Marvin ou no aplicativo para a próxima edição?"*.
  - Ao concluir a Etapa 6, o sistema grava o `.json` final, remove o checkpoint, registra o bloqueio de reenvio para `(UC, caso_id, RA)` e envia automaticamente o backup do `.json` para o Google Drive.

### 1.2 As 4 Unidades Curriculares e seus Entrypoints de Produção

O Streamlit Community Cloud exige uma tripla única `(Repository, Branch, Main file path)` por aplicativo. Por isso, o repositório (`projeto-42-pedagogico/marvin`, branch `main`) mantém **um único motor em `app/`** e **4 entrypoints dedicados** (cada um pré-fixa `PROJETO42_UC` antes de executar `run_app()`):

| UC (`PROJETO42_UC`) | Disciplina | Main file path | Caso Principal | URL Estudantes | URL Painel Docente |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `Perfilagem` | Propriedade das Rochas e Perfilagem de Poços | `app/main_perfilagem.py` | `poco_exercicio_01` | https://projeto42-perfilagem-pocos.streamlit.app/ | https://projeto42-perfilagem-pocos.streamlit.app/?docente=1 |
| `Geof_HC` | Geofísica de Hidrocarbonetos | `app/main_geof_hc.py` | `exploracao_multimetodo_01` | https://projeto42-geofisica-hidrocarbonetos.streamlit.app/ | https://projeto42-geofisica-hidrocarbonetos.streamlit.app/?docente=1 |
| `Geof_Amb` | Geofísica Ambiental | `app/main_geof_amb.py` | `investigacao_ambiental_01` | https://projeto42-geofisica-ambiental.streamlit.app/ | https://projeto42-geofisica-ambiental.streamlit.app/?docente=1 |
| `Geof_Mar` | Geofísica Marinha | `app/main_geof_mar.py` | `levantamento_marinho_01` | https://projeto42-geofisica-marinha.streamlit.app/ | https://projeto42-geofisica-marinha.streamlit.app/?docente=1 |

### 1.3 Separação das 4 Camadas de Infraestrutura em Produção

Compreender a responsabilidade de cada serviço evita perda de dados em produção:

1. **Streamlit Community Cloud (Container Efêmero):**
   - Executa a interface web (`app/main_*.py`) e guarda temporariamente os arquivos de sessão em `uc/<UC>/logs_processo/` e `checkpoints/`.
   - **Atenção:** o disco do container é **efêmero** — um redeploy (`git push` na `main`), `Reboot app` ou hibernação por inatividade zera os arquivos gravados apenas no disco do container.
2. **API Gemini (`google-genai`):**
   - Processa os turnos socráticos das Etapas 1–5 (`gemini-2.5-flash`), com otimização de tokens (v3.0.4: visão condicional, prefixo estático cacheável, `ThinkingConfig` enxuto e janela dos últimos 4 turnos).
   - Consulta a biblioteca indexada em 2 camadas (`uc/<UC>/biblioteca_consulta/indice_fontes.json`): **Camada 1** (`SLIDES/<UC>` — primária para dicas/citações) e **Camada 2** (`98_MATERIAL` — complementar via BM25).
3. **GitHub — Branch `estado-conclusoes` (Trava Durável LGPD por Hash SHA-256):**
   - Mantida por `app/conclusoes_store.py` em uma **branch separada da `main`** (`estado-conclusoes`, arquivo `conclusoes_etapa6.json`), de modo que cada entrega **não dispara redeploy** dos apps.
   - Armazena **exclusivamente hashes SHA-256** de `(UC, caso_id, RA)` e eventuais timestamps de desbloqueio docente (`desbloqueios`), sem jamais gravar nome ou matrícula em texto claro.
   - Sobrevive a qualquer reinício do Streamlit Cloud, impedindo que alunos regulares enviem duas vezes o mesmo caso.
4. **Google Drive — Pasta `Projeto42_Entregas` via Google Apps Script (Armazenamento Permanente dos JSONs):**
   - Mantido por `app/drive_backup.py`: ao finalizar a Etapa 6, o app envia automaticamente o `.json` completo via `POST` JSON para o Web App do Google Apps Script, que salva o arquivo em `Projeto42_Entregas/<UC>/<caso_id>/<arquivo>.json`.
   - É tolerante a falhas: se houver oscilação de rede, a entrega do estudante continua normalmente (o comprovante `.JSON` local é gerado para download) e o docente pode reenviar pendentes depois pelo Painel do Professor.

---

## 2. Configuração Inicial do Zero (Infraestrutura e Secrets)

### 2.1 Ambiente Local (WSL2 / Linux)

Todo comando Python deste projeto deve usar exclusivamente o ambiente virtual dedicado:

```bash
/home/fabio/venvs/projeto42/bin/python
/home/fabio/venvs/projeto42/bin/pip
/home/fabio/venvs/projeto42/bin/streamlit
```

Crie também o diretório externo de operação (fora do Git) para guardar credenciais locais, backups, diário de operações e planilhas consolidadas:

```bash
mkdir -p ~/backups_projeto42/relatorios_consolidados
```

### 2.2 Todas as Variáveis de Secrets (`.streamlit/secrets.toml.example`)

No Streamlit Community Cloud, vá em **Manage app → Settings → Secrets** (ou, localmente, crie `.streamlit/secrets.toml`, que é ignorado pelo Git). Todas as chaves suportadas:

| Variável | Obrigatória? | Onde é lida | Finalidade e Exemplo Fictício |
| :--- | :---: | :--- | :--- |
| `GEMINI_API_KEY` | **Sim** | `app/main.py`, `app/socratic_engine.py` | Chave da API do Google AI Studio (`"AIzaSy_EXEMPLO_FICTICIO_AQUI"`). |
| `DOCENTE_SENHA` | **Sim** (em produção) | `app/pages/painel_professor.py` | Senha forte para autenticar no `?docente=1` (`"SenhaDocenteFicticia#2026"`). Fallback legado: `SENHA_PROFESSOR`. |
| `PROJETO42_UC` | Opcional nos `main_*.py` | `app/uc_paths.py` | Define a UC ativa (`"Perfilagem"`, `"Geof_HC"`, `"Geof_Amb"` ou `"Geof_Mar"`). Nos 4 entrypoints `app/main_*.py`, já vem pré-fixada. |
| `PROJETO42_MODO` | **Sim** | `app/main.py`, `app/socratic_engine.py` | `"teste_docente"` (10 questões, login livre), `"piloto_turma"` (10 questões, login por RA) ou `"producao_real"` (18 questões, login por RA). |
| `TURMA_AUTORIZADA_CSV` | **Sim** (em nuvem) | `app/turma_loader.py` | Bloco CSV multilinha com os RAs e nomes autorizados da turma (suporta blocos `# VESPERTINO` e `# NOTURNO`). |
| `PROJETO42_GITHUB_TOKEN` | Recomendada | `app/conclusoes_store.py` | Fine-Grained PAT do GitHub com `Contents: Read and Write` no repositório `projeto-42-pedagogico/marvin` (fallback: `GITHUB_TOKEN`). |
| `PROJETO42_GITHUB_REPO` | Recomendada | `app/conclusoes_store.py` | Repositório destino no formato `owner/repo`, ex.: `"projeto-42-pedagogico/marvin"` (fallback: `GITHUB_REPO`). |
| `PROJETO42_GITHUB_BRANCH` | Opcional | `app/conclusoes_store.py` | Branch dedicada da trava pós-Etapa 6. Padrão: `"estado-conclusoes"`. |
| `PROJETO42_DRIVE_WEBHOOK_URL` | Recomendada | `app/drive_backup.py` | URL `/exec` do Web App do Google Apps Script (`"https://script.google.com/macros/s/EXEMPLO_ID/exec"`). |
| `PROJETO42_DRIVE_SECRET` | Recomendada | `app/drive_backup.py` | Segredo compartilhado validado pelo Apps Script para aceitar `ping` e `upload` (`"segredo_drive_ficticio_2026"`). |

Exemplo completo de bloco **Secrets** (com dados 100% fictícios):

```toml
GEMINI_API_KEY = "AIzaSy_SUA_CHAVE_DO_GOOGLE_AI_STUDIO"
DOCENTE_SENHA = "SuaSenhaForteAqui!2026"
PROJETO42_UC = "Geof_Mar"
PROJETO42_MODO = "piloto_turma"

PROJETO42_GITHUB_TOKEN = "github_pat_SEU_TOKEN_CONTENTS_READ_WRITE"
PROJETO42_GITHUB_REPO = "projeto-42-pedagogico/marvin"
PROJETO42_GITHUB_BRANCH = "estado-conclusoes"

PROJETO42_DRIVE_WEBHOOK_URL = "https://script.google.com/macros/s/SEU_DEPLOYMENT_ID/exec"
PROJETO42_DRIVE_SECRET = "seu_segredo_compartilhado_forte"

TURMA_AUTORIZADA_CSV = """
ra,nome_completo
# VESPERTINO
202601,Estudante Teste 1
202602,Estudante Teste 2
100001,Ana Clara Exemplo
100002,Bruno Henrique Exemplo
# NOTURNO
100003,Carla Fernanda Exemplo
100004,Diego Santos Exemplo
"""
```

### 2.3 Montagem de `TURMA_AUTORIZADA_CSV` (Turnos `# VESPERTINO` / `# NOTURNO` e RAs de Teste)

- **RAs de teste sempre isentos de bloqueio:** `202601` e `202602`. Inclua-os no `TURMA_AUTORIZADA_CSV` para testar os apps em produção quantas vezes quiser — eles **nunca** são bloqueados na Etapa 6 e são **automaticamente filtrados** das notas pelo consolidador (`scripts/consolidar_notas_drive.py`).
- **Blocos por turno:** qualquer linha iniciada por `#` após o cabeçalho `ra,nome_completo` define um bloco de turno (ex.: `# VESPERTINO`, `# NOTURNO`). O Painel do Professor e o consolidador do Drive separam automaticamente as tabelas, abas e CSVs por turno, ordenando os nomes em ordem alfabética PT-BR (A–Z).
- **Gerar automaticamente a partir das listas institucionais UNIFESP (`.csv` ou `.xlsx`):**

```bash
# Turma única (ex.: Perfilagem, Geof_HC ou Geof_Amb)
/home/fabio/venvs/projeto42/bin/python app/turma_loader.py \
  --entrada ~/backups_projeto42/lista_geof_hc.xlsx \
  --gerar-secrets

# Turma com dois turnos (ex.: Geof_Mar — Vespertino e Noturno)
/home/fabio/venvs/projeto42/bin/python app/turma_loader.py \
  --bloco VESPERTINO:~/backups_projeto42/lista_vespertino.csv \
  --bloco NOTURNO:~/backups_projeto42/lista_noturno.csv \
  --gerar-secrets
```

*(Depois de gerar o bloco TOML, adicione manualmente `202601,Estudante Teste 1` e `202602,Estudante Teste 2` para testes docentes, se ainda não estiverem na lista.)*

### 2.4 Gerar ou Renovar o Fine-Grained PAT do GitHub

1. Acesse no GitHub: **Settings → Developer settings → Personal access tokens → Fine-grained tokens → Generate new token**.
2. Preencha:
   - **Token name:** ex. `projeto42-estado-conclusoes`
   - **Expiration:** escolha a validade adequada ao semestre (anote a data de vencimento no diário operacional).
   - **Resource owner:** selecione a organização **`projeto-42-pedagogico`**.
   - **Repository access:** **Only select repositories** → selecione apenas `projeto-42-pedagogico/marvin`.
   - **Repository permissions → Contents:** **Access: Read and write** (obrigatório para criar/atualizar a branch `estado-conclusoes`). Todas as demais permissões permanecem `No access`.
3. Copie o token gerado (`github_pat_...`) imediatamente e:
   - Salve-o localmente **fora do Git** em `~/backups_projeto42/git_fine-grained_PAT` com permissão restrita:
     ```bash
     printf '%s\n' 'github_pat_COLE_SEU_TOKEN_AQUI' > ~/backups_projeto42/git_fine-grained_PAT
     chmod 600 ~/backups_projeto42/git_fine-grained_PAT
     ```
   - Cole o mesmo token em `PROJETO42_GITHUB_TOKEN` nos **Secrets** de cada um dos 4 apps no Streamlit Cloud.
   - Valide em `?docente=1` clicando em **🔍 Testar Conexão GitHub**.

### 2.5 Passo a Passo Completo: Google Drive + Google Apps Script (`Projeto42_Entregas`)

#### Passo 1 — Criar a pasta restrita no Google Drive
1. Acesse seu Google Drive (conta docente) e crie a pasta **`Projeto42_Entregas`**.
2. Mantenha o compartilhamento como **Restrito** (somente você tem acesso). Os estudantes **não** precisam de acesso à pasta — quem grava nela é o seu próprio script autenticado como você.

#### Passo 2 — Criar o Google Apps Script (`Código.gs`)
1. Acesse https://script.google.com/ e clique em **Novo projeto** (ex.: `Projeto42_Drive_Webhook`).
2. Substitua o conteúdo de `Código.gs` pelo código abaixo (definindo o mesmo segredo que irá em `PROJETO42_DRIVE_SECRET`):

```javascript
const ROOT_FOLDER_NAME = 'Projeto42_Entregas';
const SHARED_SECRET = 'COLE_AQUI_UM_SEGREDO_FORTE_E_UNICO';

function getOrCreateFolder_(parent, name) {
  const safeName = String(name || 'Geral').replace(/[\\/:*?"<>|]+/g, '_').trim() || 'Geral';
  const it = parent.getFoldersByName(safeName);
  return it.hasNext() ? it.next() : parent.createFolder(safeName);
}

function getRootFolder_() {
  const it = DriveApp.getFoldersByName(ROOT_FOLDER_NAME);
  return it.hasNext() ? it.next() : DriveApp.createFolder(ROOT_FOLDER_NAME);
}

function jsonResponse_(obj) {
  return ContentService
    .createTextOutput(JSON.stringify(obj))
    .setMimeType(ContentService.MimeType.JSON);
}

function doPost(e) {
  try {
    const body = JSON.parse((e && e.postData && e.postData.contents) || '{}');
    if (!body.secret || body.secret !== SHARED_SECRET) {
      return jsonResponse_({ ok: false, error: 'unauthorized: segredo invalido' });
    }

    const root = getRootFolder_();
    if (body.action === 'ping') {
      return jsonResponse_({ ok: true, folder: root.getName(), message: 'pong' });
    }

    if (body.action === 'upload') {
      const ucFolder = getOrCreateFolder_(root, body.uc || 'Sem_UC');
      const casoFolder = getOrCreateFolder_(ucFolder, body.caso_id || 'Sem_Caso');
      const filename = String(body.filename || ('entrega_' + Date.now() + '.json'));
      const content = String(body.content || '{}');

      // Evita duplicar arquivo com o mesmo nome: atualiza se já existir
      const existing = casoFolder.getFilesByName(filename);
      let file;
      if (existing.hasNext()) {
        file = existing.next();
        file.setContent(content);
      } else {
        file = casoFolder.createFile(filename, content, 'application/json');
      }
      return jsonResponse_({
        ok: true,
        fileId: file.getId(),
        folder: root.getName() + '/' + ucFolder.getName() + '/' + casoFolder.getName(),
        filename: filename
      });
    }

    return jsonResponse_({ ok: false, error: 'Acao desconhecida: ' + body.action });
  } catch (err) {
    return jsonResponse_({ ok: false, error: String(err) });
  }
}
```

3. Salve o projeto (`Ctrl+S`).

#### Passo 3 — Implantar como App da Web e entender o aviso "App não verificado"
1. Clique em **Implantar → Nova implantação**.
2. Em **Selecionar tipo** (ícone de engrenagem), escolha **App da Web**.
3. Configure exatamente:
   - **Descrição:** `Projeto 42 Webhook v1`
   - **Executar como:** **Eu** *(permite gravar na sua pasta restrita `Projeto42_Entregas`)*
   - **Quem pode acessar:** **Qualquer pessoa** *(permite que os servidores do Streamlit enviem requisições `POST`; o controle de segurança real é feito pela checagem obrigatória de `SHARED_SECRET` no `doPost`)*
4. Clique em **Implantar** e depois em **Autorizar acesso**.
5. **Aviso "O Google não verificou este app":**
   - Esse aviso aparece **sempre** para scripts pessoais do Apps Script que não foram publicados na Google Workspace Marketplace — é o comportamento normal esperado.
   - Clique em **Avançado → Acessar Projeto42_Drive_Webhook (não seguro) → Permitir**.
6. Copie a **URL do App da Web** (termina obrigatoriamente em **`/exec`**) e configure nos Secrets de cada app Streamlit:
   - `PROJETO42_DRIVE_WEBHOOK_URL = "https://script.google.com/macros/s/.../exec"`
   - `PROJETO42_DRIVE_SECRET = "<MESMO_SHARED_SECRET>"`

#### Passo 4 — Como rotacionar `PROJETO42_DRIVE_SECRET` SEM mudar a URL `/exec`
Se precisar trocar o segredo compartilhado no futuro:
1. No Apps Script, edite o valor de `SHARED_SECRET` em `Código.gs` e salve (`Ctrl+S`).
2. **NÃO** clique em "Nova implantação" (isso criaria outra URL `/exec`). Em vez disso, clique em **Implantar → Gerenciar implantações**.
3. Clique no **ícone de lápis (Editar)** na implantação ativa.
4. No campo **Versão**, selecione **Nova versão** e clique em **Implantar**. A URL `/exec` permanece **idêntica**.
5. Atualize `PROJETO42_DRIVE_SECRET` nos **Secrets** dos 4 apps no Streamlit Cloud e teste com **🔍 Testar Conexão Google Drive** em `?docente=1`.

---

## 3. Operação do Painel do Professor (`?docente=1`)

Acesse `<URL_DO_APP>/?docente=1`, informe `DOCENTE_SENHA` na barra lateral e clique em **Entrar no Painel**.

### 3.1 Seção `🔓 Controle de Conclusões e Desbloqueio Pontual — Etapa 6`
- **Status GitHub:** exibe se `PROJETO42_GITHUB_TOKEN` foi detectado (`Sim`/`Não` + origem, nunca o valor), repositório, branch (`estado-conclusoes`) e eventual último erro HTTP sanitizado.
- **🔍 Testar Conexão GitHub:** testa permissão de acesso/escrita no repositório e informa se a branch `estado-conclusoes` existe e quantos hashes possui.
- **🔄 Sincronizar Conclusões Locais → GitHub:** varre os `.json` finalizados no disco do container e o arquivo `conclusoes_etapa6.json`, enviando os hashes SHA-256 pendentes para `estado-conclusoes` (cria a branch automaticamente se ainda não existir).
- **Tabela de conclusões locais:** mostra os RAs com conclusão ativa no container atual.
- **Formulário Consulta / Desbloqueio Pontual:**
  - **🔍 Consultar Status:** verifica localmente, no GitHub e nos logs em disco se o RA está bloqueado ou liberado para o caso selecionado.
  - **🔓 Desbloquear RA para Novo Envio:** remove o bloqueio do RA no store local e no GitHub e grava um timestamp `desbloqueado_em_iso` posterior aos logs antigos — **preservando intactos os arquivos JSON anteriores para auditoria**, liberando uma nova tentativa e rebloqueando automaticamente assim que o estudante concluir novamente a Etapa 6.

### 3.2 Seção `☁️ Backup Automático no Google Drive`
- **Status Drive:** mostra se a integração está configurada (`Sim`/`Não`, origem e apenas o hostname, sem jamais exibir a URL completa nem `PROJETO42_DRIVE_SECRET`) e o último status sanitizado (`drive_status.json`).
- **🔍 Testar Conexão Google Drive:** envia `action="ping"` com o segredo e mostra a resposta real do Apps Script (ex.: `HTTP 200`).
- **☁️ Enviar JSONs Locais → Google Drive:** varre todos os `.json` finalizados presentes no container atual (ignorando `estado/` e `checkpoints/`) e reenvia ao Google Drive. Útil após qualquer oscilação momentânea de rede.

### 3.3 Checkpoints, Métricas, Abas de Auditoria e Downloads
- **⏳ Sessões em andamento:** lista estudantes com checkpoint ativo (ainda respondendo às Etapas 1–5 ou aguardando enviar a Etapa 6).
- **Filtros na barra lateral:** filtre por **Caso de Estudo**, **Modo Operacional** e **Matrícula (RA)**.
- **Resumo da Turma (0–10):** sessões finalizadas, média, mediana, desvio padrão, notas `< 4,0` e adesão à Etapa 6.
- **Aba `📋 Notas e Processo (0–10)`:**
  - Tabelas em **ordem alfabética PT-BR (A–Z)** — separadas por bloco de turno (`VESPERTINO`, `NOTURNO`, etc.) quando definidos no `TURMA_AUTORIZADA_CSV`.
  - Gráfico comparativo **Processo (8,0 pts) vs. Resultado (2,0 pts)** e **⚠️ Flags de Atenção** (pedidos de atalho `> 30%`, nota `10,00`, encerramento antecipado/incompleto).
  - Botões **📥 Baixar Consolidado (.CSV)** e **📥 Baixar Todos os Logs (.ZIP)** (para backup imediato do container atual).
- **Aba `🔍 Auditoria por Sessão`:** drill-down por estudante com nota por questão, fator aplicado, citações validadas, lacunas, feedback da Etapa 6 e timeline completa de turnos.
- **Aba `📝 Feedbacks do App (Etapa 6)`:** médias de UX (Usabilidade, Clareza do Marvin, Visualização) por dispositivo e lista de sugestões de melhoria ordenadas por bloco/A–Z.

---

## 4. Rotina Operacional Cronológica (Pré-Aula, Durante, Pós-Aula e Manutenção)

### 4.1 Pré-Aula (15–30 min antes de liberar o link à turma)
1. Confirme nos **Secrets** do app da UC que `PROJETO42_MODO` (`piloto_turma` ou `producao_real`) e `TURMA_AUTORIZADA_CSV` estão atualizados (incluindo `202601` e `202602`).
2. Acesse `<URL_DO_APP>/?docente=1`, entre com `DOCENTE_SENHA` e clique em:
   - **🔍 Testar Conexão GitHub** → deve responder `✅ OK`.
   - **🔍 Testar Conexão Google Drive** → deve responder `✅ OK`.
3. Opcional: faça um teste rápido com RA `202601` (sempre isento) para confirmar abertura da Etapa 1 e renderização do enunciado PDF.
4. **Regra de ouro:** **NÃO execute `git push` nem `Reboot app`** depois que a turma começar a responder.

### 4.2 Durante a Aula / Janela de Avaliação
- Acompanhe em `?docente=1` o expander **⏳ Sessões em andamento** e as entregas finalizadas.
- Se a página de um aluno recarregar antes da Etapa 6: basta ele digitar o mesmo RA e clicar em **▶️ Retomar sessão em andamento**.
- Se um aluno sofrer problema técnico real após já ter finalizado e precisar refazer: use **🔓 Desbloquear RA para Novo Envio** em `?docente=1`.
- Se algum aluno relatar falha no salvamento remoto do Drive: clique em **☁️ Enviar JSONs Locais → Google Drive** no painel (ou baixe o `.ZIP` local).

### 4.3 Pós-Aula e Fechamento de Notas
1. Em `?docente=1`, clique em **🔄 Sincronizar Conclusões Locais → GitHub** e **☁️ Enviar JSONs Locais → Google Drive** para garantir 100% de sincronismo antes de qualquer manutenção.
2. No Google Drive, baixe a pasta da UC dentro de `Projeto42_Entregas/` (ex.: `Projeto42_Entregas/Geof_Mar`) e descompacte em `~/Downloads/Projeto42_Entregas/Geof_Mar` (ou em `~/backups_projeto42/`).
3. Rode o consolidador oficial para gerar a planilha Excel multi-abas (com abas por turno, ausentes, feedbacks da Etapa 6 e auditoria) + CSVs por turno fora do Git:

```bash
./scripts/consolidar_notas_drive.py \
  --entrada ~/Downloads/Projeto42_Entregas/Geof_Mar \
  --uc Geof_Mar \
  --turma-csv ~/backups_projeto42/turma_geof_mar.csv
```

4. *(Opcional — importação direta 4 colunas no Moodle PT-BR a partir de pasta local ou ZIP de envios do Moodle):*

```bash
/home/fabio/venvs/projeto42/bin/python app/consolidar_turma.py \
  --uc Geof_Mar \
  --entrada ~/Downloads/Projeto42_Entregas/Geof_Mar \
  --turma ~/backups_projeto42/turma_geof_mar.csv \
  --saida ~/backups_projeto42/relatorios_moodle_geof_mar \
  --politica maior_nota
```

5. Anote o fechamento no diário operacional fora do Git:

```bash
./scripts/diario_operacoes.sh "Fechamento Geof_Mar: JSONs baixados do Drive e notas consolidadas."
```

### 4.4 Manutenção (Fora do Horário de Turma Ativa)
- **Atualizou slides em `98_MATERIAL/SLIDES/<UC>`?** Rode `./scripts/reindexar_uc.sh <UC>` e publique com `./scripts/publicar_main.sh`.
- **Substituiu `enunciado.pdf` em `uc/<UC>/casos/<caso_id>/`?** O visualizador 170 DPI atualiza automaticamente pelo `mtime` do arquivo — basta publicar na `main`.
- **Alterou código ou docs?** Sempre publique via `./scripts/publicar_main.sh` (nunca dê `git add .` nem `git push` cego) e, se o Streamlit Cloud não refletir imediatamente, clique em **Manage app → Reboot app**.

---

## 5. Catálogo Completo de Scripts (`scripts/`)

Todos os utilitários da pasta `scripts/` são executáveis (`chmod +x`) e devem ser acionados a partir da raiz do repositório (`/home/fabio/dev/agentes/projeto_42/marvin`).

### 5.1 Tabela-Resumo de Todos os Scripts

| Script | O que faz | Quando usar | Idempotência |
| :--- | :--- | :--- | :--- |
| `scripts/consolidar_notas_drive.py` | Consolida os `.json` baixados de `Projeto42_Entregas` em Excel `.xlsx` multi-abas (por turno, ausentes, Etapa 6, auditoria) + CSVs por turno fora do Git. | No pós-aula / fechamento de notas. | **Sim — pode repetir sem risco** (somente leitura na entrada; gera novos arquivos datados na saída). |
| `scripts/publicar_main.sh` | Valida branch `main`, bloqueia vazamentos LGPD/PAT/secrets, mostra `git status --short`, pede confirmação `s/N`, faz `git commit` e `git push origin main`. | Sempre que for publicar alterações revisadas para os apps em produção. | **Exige atenção** — cria commit e faz `push` (dispara redeploy nos apps; só rodar sem turma ativa). |
| `scripts/registrar_bloqueio_ra.py` | Registra manualmente hashes SHA-256 de 1 ou mais RAs no store local e na branch remota `estado-conclusoes` do GitHub. | Backfill manual de alunos que entregaram antes da ativação do GitHub ou após reset de disco. | **Sim — pode repetir sem risco** (gravação idempotente; ignora `202601`/`202602`). |
| `scripts/reindexar_uc.sh` | Reindexa slides + `98_MATERIAL` (`app/indexar_fontes.py`) para uma UC ou `todas`, exibe tamanho do `indice_fontes.json` e sugere o comando de publicação. | Sempre que adicionar ou editar PDFs de aula em `SLIDES/<UC>`. | **Sim — pode repetir sem risco** (regenera o índice de forma determinística). |
| `scripts/diario_operacoes.sh` | Anexa linha datada em `~/backups_projeto42/DIARIO_OPERACOES.md` (fora do Git) e exibe as últimas 5 entradas. | Após publicações, renovações de token, desbloqueios ou fechamentos de turma. | **Exige atenção** — seguro, mas cada execução anexa uma nova linha no diário. |

---

### 5.2 `scripts/consolidar_notas_drive.py`

- **O que executa:** varre recursivamente (`rglob("*.json")`) a pasta local baixada do Google Drive (`Projeto42_Entregas`), ignora automaticamente subpastas técnicas (`estado/`, `checkpoints/`, `_TESTE_CONEXAO/`) e arquivos não finalizados/corrompidos (registrando todos na aba `Auditoria`), aplica filtro padrão contra RAs de teste (`202601`/`202602`), resolve duplicatas conforme o critério escolhido, cruza opcionalmente com um CSV/XLSX de turma (`# VESPERTINO`/`# NOTURNO`) e gera fora do Git uma planilha `.xlsx` (abas `Resumo_Geral` com estatísticas por turno, uma aba por turno encontrado, `Ausentes_por_Turno`, `Feedback_Etapa6` e `Auditoria`) e arquivos `.csv` (`utf-8-sig`) geral e por turno.
- **Quando usar:** após baixar os JSONs do Google Drive para fechar notas e auditar feedbacks da Etapa 6.
- **Sintaxe completa:**
  ```bash
  ./scripts/consolidar_notas_drive.py \
    --entrada <PASTA_JSONS_DRIVE> \
    [--saida <DIR_SAIDA_FORA_DO_GIT>] \
    [--uc {Perfilagem,Geof_HC,Geof_Amb,Geof_Mar}] \
    [--caso <CASO_ID>] \
    [--turma-csv <ARQUIVO_TURMA_CSV_OU_XLSX>] \
    [--incluir-testes] \
    [--criterio-duplicata {mais_recente,maior_nota,todas}] \
    [--separador-csv ";"]
  ```
  - `--entrada` *(obrigatório)*: pasta local com os JSONs baixados do Google Drive.
  - `--saida` *(opcional)*: diretório de saída. Padrão seguro: `~/backups_projeto42/relatorios_consolidados/`. Se apontar para dentro do repositório Git, o script emite aviso explícito de LGPD.
  - `--uc` *(opcional)*: filtra apenas uma UC (`Perfilagem`, `Geof_HC`, `Geof_Amb`, `Geof_Mar`).
  - `--caso` *(opcional)*: filtra apenas um `caso_id`.
  - `--turma-csv` *(opcional)*: CSV/XLSX da turma (mesmo formato de `TURMA_AUTORIZADA_CSV`, com suporte a `# VESPERTINO` e `# NOTURNO`) para padronizar nome/turno e gerar a aba `Ausentes_por_Turno`.
  - `--incluir-testes` *(flag, padrão `False`)*: inclui RAs `202601`/`202602` nas abas de notas (por padrão, ficam registrados apenas na aba `Auditoria`).
  - `--criterio-duplicata` *(padrão `mais_recente`)*: `mais_recente` | `maior_nota` | `todas` quando um mesmo RA tem mais de um JSON (ex.: após desbloqueio docente).
  - `--separador-csv` *(padrão `;`)*: delimitador dos CSVs em `utf-8-sig` (abre direto no Excel PT-BR).
- **Exemplos prontos para copiar:**
  ```bash
  # Consolidação completa de Geof_Mar com lista de turma (gera Vespertino, Noturno e Ausentes_por_Turno)
  ./scripts/consolidar_notas_drive.py \
    --entrada ~/Downloads/Projeto42_Entregas/Geof_Mar \
    --uc Geof_Mar \
    --turma-csv ~/backups_projeto42/turma_geof_mar.csv

  # Consolidar escolhendo maior nota em caso de desbloqueio e usando vírgula nos CSVs
  ./scripts/consolidar_notas_drive.py \
    --entrada ~/Downloads/Projeto42_Entregas \
    --uc Perfilagem \
    --caso poco_exercicio_01 \
    --criterio-duplicata maior_nota \
    --separador-csv ","
  ```
- **Idempotência:** **Sim — pode repetir sem risco.** Não altera nenhum arquivo da pasta `--entrada` e cria relatórios novos com timestamp na pasta `--saida`.

---

### 5.3 `scripts/publicar_main.sh`

- **O que executa:** garante que o Git está na branch `main`, varre arquivos passados por argumento, arquivos em stage e arquivos não ignorados no workspace contra padrões sensíveis (PATs, `secrets.toml`, `.env`, `listadeestudante*`, `turma_autorizada*`, `98_MATERIAL`, `fontes_slides`, `logs_processo/estado/`, logs JSON e planilhas), abortando com código `2` se houver qualquer risco. Se tudo estiver limpo, exibe `git status --short` e os arquivos em stage, exige confirmação explícita (`s/N`) lembrando da janela sem turma ativa, executa `git commit` e faz `git push origin main`.
- **Quando usar:** sempre que precisar publicar código, enunciados, índices ou documentação na branch `main`.
- **Sintaxe completa:**
  ```bash
  ./scripts/publicar_main.sh "<mensagem de commit>" [arquivo1 arquivo2 ...]
  ```
- **Exemplos prontos para copiar:**
  ```bash
  # Passando explicitamente os arquivos a incluir no commit (recomendado)
  ./scripts/publicar_main.sh "fix(drive): corrigir redirect 302" app/drive_backup.py ESTADO_PROJETO.md

  # Usando apenas o que você já adicionou manualmente com 'git add'
  git add MANUAL_DOCENTE.md scripts/README.md
  ./scripts/publicar_main.sh "docs: atualizar manual docente"
  ```
- **Idempotência:** **Exige atenção.** Cria um commit real e executa `git push origin main`, o que dispara redeploy automático nos 4 apps do Streamlit Community Cloud. **Nunca execute com turma respondendo.**

---

### 5.4 `scripts/registrar_bloqueio_ra.py`

- **O que executa:** lê o PAT do GitHub de `--pat-file` (ou de `PROJETO42_GITHUB_TOKEN`), registra cada RA informado em `--ras` via `conclusoes_store.registrar_conclusao(..., usar_remoto=True)` (gravando **apenas hash SHA-256** na branch `estado-conclusoes` e ignorando automaticamente `202601`/`202602`) e imprime o diagnóstico final da branch remota.
- **Quando usar:** para registrar manualmente bloqueios de RAs que entregaram antes de o GitHub estar configurado ou recuperar bloqueios a partir de uma lista de entregas já baixadas.
- **Sintaxe completa:**
  ```bash
  ./scripts/registrar_bloqueio_ra.py \
    --uc {Perfilagem,Geof_HC,Geof_Amb,Geof_Mar} \
    --ras <RA1> [RA2 ...] \
    [--caso <CASO_ID>] \
    [--pat-file ~/backups_projeto42/git_fine-grained_PAT] \
    [--repo projeto-42-pedagogico/marvin] \
    [--branch estado-conclusoes] \
    [--sessao-id registro_manual_cli] \
    [--pasta-logs <DIR>] \
    [--dry-run]
  ```
- **Exemplos prontos para copiar:**
  ```bash
  # Simular primeiro sem gravar nada (detecta o caso padrão automaticamente)
  ./scripts/registrar_bloqueio_ra.py --uc Geof_Mar --ras 100001 100002 --dry-run

  # Registrar de fato no store local e na branch estado-conclusoes do GitHub
  ./scripts/registrar_bloqueio_ra.py --uc Geof_Mar --ras 100001 100002
  ```
- **Idempotência:** **Sim — pode repetir sem risco.** Reexecutar para o mesmo `(UC, caso_id, RA)` mantém o mesmo hash SHA-256 sem duplicar registros.

---

### 5.5 `scripts/reindexar_uc.sh`

- **O que executa:** roda `/home/fabio/venvs/projeto42/bin/python app/indexar_fontes.py --uc <UC>` para uma UC específica ou para todas as 4 UCs, mostra o tamanho final de `uc/<UC>/biblioteca_consulta/indice_fontes.json` (garantindo que continue leve para o Git/Cloud) e imprime o comando pronto de `./scripts/publicar_main.sh`.
- **Quando usar:** sempre que novos PDFs de slides forem colocados em `98_MATERIAL/SLIDES/<UC>` ou `config_fontes.yaml` for ajustado.
- **Sintaxe completa:**
  ```bash
  ./scripts/reindexar_uc.sh <Perfilagem|Geof_HC|Geof_Amb|Geof_Mar|todas>
  ```
- **Exemplos prontos para copiar:**
  ```bash
  ./scripts/reindexar_uc.sh Geof_Mar
  ./scripts/reindexar_uc.sh todas
  ```
- **Idempotência:** **Sim — pode repetir sem risco.** Recria `indice_fontes.json` de forma determinística sem alterar os PDFs originais.

---

### 5.6 `scripts/diario_operacoes.sh`

- **O que executa:** anexa uma linha datada (`- [YYYY-MM-DD HH:MM] <texto>`) em `~/backups_projeto42/DIARIO_OPERACOES.md` (criando pasta e cabeçalho se ainda não existirem, sempre **fora do Git**) e imprime as últimas 5 entradas registradas. Aceita a variável de ambiente opcional `PROJETO42_DIARIO_ARQ` para redirecionar o arquivo em testes.
- **Quando usar:** para manter trilha histórica pessoal de publicações, renovações de PAT/secrets, incidentes e fechamentos de turma.
- **Sintaxe completa:**
  ```bash
  ./scripts/diario_operacoes.sh "<texto do que foi feito>"
  ```
- **Exemplos prontos para copiar:**
  ```bash
  ./scripts/diario_operacoes.sh "Renovado PAT GitHub (validade 90 dias) nos 4 apps do Streamlit Cloud"
  ./scripts/diario_operacoes.sh "Turma Geof_Mar consolidada via consolidar_notas_drive.py"
  ```
- **Idempotência:** **Exige atenção.** É seguro repetir, porém cada chamada anexa uma nova linha datada ao final do diário.

---

## 6. Segurança, Privacidade e LGPD

### 6.1 O que NUNCA pode entrar no repositório Git
- **Credenciais e tokens:** `GEMINI_API_KEY`, `DOCENTE_SENHA`, `PROJETO42_GITHUB_TOKEN`, `PROJETO42_DRIVE_WEBHOOK_URL`, `PROJETO42_DRIVE_SECRET`, `.streamlit/secrets.toml`, arquivos `*PAT*`, `.env*`.
- **Dados pessoais de estudantes (LGPD):** `uc/*/config/turma_autorizada.*`, `uc/*/config/listadeestudante*.*`, logs de sessões (`uc/*/logs_processo/*.json`, `checkpoints/*.json`, `estado/`), planilhas de notas (`uc/*/relatorios/*.csv`, `*.xlsx`). Apenas `uc/*/config/turma_exemplo.csv` (com RAs fictícios `202601`/`202602`) é versionado.
- **Direitos autorais (`98_MATERIAL`):** symlinks e PDFs em `uc/*/biblioteca_consulta/fontes_slides`, `material_central` e `fontes_pdf` (apenas `config_fontes.yaml` e o índice textual leve `indice_fontes.json` são versionados).
- **Sigilo pedagógico:** o bloco `gabarito_interno_tutor` dos arquivos `uc/*/casos/*/caso_config.yaml` nunca é exibido na interface do estudante.

### 6.2 Estrutura Recomendada Fora do Git (`~/backups_projeto42/`)

```text
~/backups_projeto42/
├── git_fine-grained_PAT          # PAT GitHub (chmod 600) usado por registrar_bloqueio_ra.py
├── DIARIO_OPERACOES.md           # Diário mantido por scripts/diario_operacoes.sh
├── turma_geof_mar.csv            # Listas reais de turma para cruzamento offline
└── relatorios_consolidados/      # Saída padrão de scripts/consolidar_notas_drive.py (.xlsx/.csv)
```

### 6.3 Camadas Automáticas de Blindagem
- **GitHub `estado-conclusoes`:** recebe apenas hashes SHA-256 (`projeto42:v1:<UC>:<caso_id>:<RA>`) — impossível recuperar RA ou nome a partir do repositório.
- **Diagnósticos sanitizados:** `logs_processo/estado/github_status.json` e `drive_status.json` (ambos gitignored) removem automaticamente qualquer ocorrência de tokens, segredos, URLs `/exec` completas e HTML bruto antes de gravar ou exibir na tela.
- **Trava no `scripts/publicar_main.sh`:** aborta automaticamente se encontrar qualquer arquivo sensível no stage, nos argumentos ou solto no workspace.

---

## 7. Solução de Problemas Comuns (Troubleshooting)

| Sintoma / Incidente | Causa Provável | Como Resolver |
| :--- | :--- | :--- |
| **Aluno travou ou recarregou a página antes da Etapa 6** | Queda de internet ou aba fechada no celular/PC. | Peça para o estudante abrir o link novamente, digitar o **mesmo RA** na barra lateral e clicar em **▶️ Retomar sessão em andamento**. O progresso das Etapas 1–5 é salvo em checkpoint a cada questão. |
| **Aluno enviou a Etapa 6 mas precisa refazer por falha técnica real** | Bloqueio ativo pós-Etapa 6 (local/GitHub/log). | Entre em `?docente=1` → **🔓 Controle de Conclusões e Desbloqueio Pontual — Etapa 6**, selecione o caso, digite o RA e clique em **🔓 Desbloquear RA para Novo Envio**. O JSON antigo permanece salvo para auditoria e o aluno fica liberado para 1 nova tentativa. |
| **Botão ou correção nova não apareceu após `git push`** | Cache/worker antigo no Streamlit Community Cloud. | No painel do Streamlit Cloud, clique em **Manage app → ⋮ → Reboot app** *(apenas quando não houver turma respondendo no momento)*. |
| **Drive retorna `HTTP 404` ou `Resposta HTML de erro`** | URL incorreta (não termina em `/exec`), implantação antiga removida ou Web App sem acesso `"Qualquer pessoa"`. | Confira se `PROJETO42_DRIVE_WEBHOOK_URL` termina em `/exec`, verifique no Apps Script se **Quem pode acessar** está como **Qualquer pessoa**, e confirme que a versão do app está em `v3.0.7a+` (correção do cabeçalho `Host` no redirect 302). Teste com **🔍 Testar Conexão Google Drive**. |
| **Drive retorna `unauthorized` / segredo inválido** | Divergência entre `SHARED_SECRET` no `Código.gs` e `PROJETO42_DRIVE_SECRET` nos Secrets, ou edição do `Código.gs` sem publicar **Nova versão**. | No Apps Script, abra **Implantar → Gerenciar implantações → Editar → Nova versão → Implantar**; confira espaços extras no Secret do Streamlit Cloud e clique em **🔍 Testar Conexão Google Drive**. |
| **GitHub retorna `HTTP 401` ou `HTTP 403`** | Fine-Grained PAT expirado, emitido para o `Resource owner` errado ou sem permissão `Contents: Read and Write` no repositório `projeto-42-pedagogico/marvin`. | Gere novo PAT seguindo a **Seção 2.4** (com `Resource owner = projeto-42-pedagogico`), atualize `~/backups_projeto42/git_fine-grained_PAT` e `PROJETO42_GITHUB_TOKEN` nos 4 apps, e valide com **🔍 Testar Conexão GitHub**. |
| **Painel Docente mostra "Nenhuma sessão finalizada" após dias sem uso** | O Streamlit Community Cloud reiniciou/hibernou o container efêmero. | **Seus dados não foram perdidos:** os `.json` permanentes estão na pasta **`Projeto42_Entregas`** do Google Drive e os bloqueios continuam ativos na branch **`estado-conclusoes`** do GitHub. Baixe os JSONs do Drive e consolide com `./scripts/consolidar_notas_drive.py`. |
| **Preciso bloquear manualmente alunos que já entregaram (ex.: backfill)** | Entregas anteriores à ativação do GitHub ou recuperadas do Drive. | Rode `./scripts/registrar_bloqueio_ra.py --uc <UC> --ras <RA1> <RA2> ...` (faça primeiro um teste com `--dry-run`). |
| **Quero atualizar o `enunciado.pdf` ou criar uma nova UC** | Evolução de material didático. | Para atualizar PDF, basta sobrescrever `uc/<UC>/casos/<caso_id>/enunciado.pdf` e publicar via `publicar_main.sh`. Para nova UC, copie `uc/Geof_HC/` para `uc/<Nova_UC>/`, crie os symlinks `fontes_slides` e `material_central`, rode `app/indexar_fontes.py --uc <Nova_UC>` e crie `app/main_<nova_uc>.py`. |
