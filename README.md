# parla — voz para o Claude Code

Dá voz ao Claude Code. Você usa o CLI normalmente; o parla fica em segundo
plano e **fala** as respostas e o que o Claude está fazendo, em português, com
voz neural — sem você precisar ficar lendo a tela.

---

## Como funciona

O parla registra *hooks* no Claude Code. Toda vez que o Claude escreve algo, usa
uma skill ou pede permissão, o evento é enviado a um pequeno daemon local
(`parla listen`) que lê o texto e fala.

Não há microfone nem transcrição — é **só saída de voz**. Você continua
digitando (ou ditando com o `/voice` nativo) como sempre.

---

## Pré-requisitos

- **Python 3.10+**
- **Claude Code CLI** instalado e funcionando

A voz neural usa o serviço gratuito da Microsoft (edge-tts) — não precisa de
chave de API, mas precisa de internet.

---

## Instalação e uso

Em todos os sistemas o fluxo é o mesmo: **instalar → registrar hooks → subir o
daemon → usar o Claude Code**. Os comandos abaixo usam `python -m parla`, que
funciona sem depender do PATH.

### Windows

```powershell
# Dentro da pasta do parla (onde está o pyproject.toml)
python -m pip install -e ".[edge]"

# Registrar os hooks no projeto atual (use --global para todos os projetos)
python -m parla install-hooks

# Subir o daemon e deixar rodando
python -m parla listen
```

### macOS

```bash
pip3 install -e ".[edge]"

python3 -m parla install-hooks

python3 -m parla listen
```

### Ubuntu / Linux

```bash
# Biblioteca de áudio (uma vez)
sudo apt install -y libportaudio2

pip3 install -e ".[edge]"

python3 -m parla install-hooks

python3 -m parla listen
```

### Usar

Com o daemon rodando, abra **outro terminal** e use o Claude Code normalmente,
no mesmo projeto onde registrou os hooks:

```bash
claude
```

As respostas saem faladas. Pronto.

> **Dica:** rode o `listen` de **dentro da pasta do parla** para ele ler o
> `.env`. Para todos os projetos narrarem, registre os hooks com `--global`.

---

## Controles (enquanto o `listen` roda)

No terminal do daemon:

- **ENTER** — pula a fala atual e vai para a próxima
- **`c` + ENTER** — pula a atual e limpa a fila inteira
- **Ctrl+C** — encerra o daemon

Também dá para pular de outro terminal ou de um atalho do sistema:

```bash
python -m parla skip      # pula a fala atual
python -m parla hush      # pula a atual e limpa a fila
```

---

## Configuração (`.env`)

Crie um arquivo `.env` na pasta do parla (já vem um pronto). As principais
opções:

| Variável | O que faz | Padrão |
|---|---|---|
| `PARLA_TTS` | Backend de voz: `edge`, `system` ou `openai` | `system` |
| `PARLA_EDGE_VOICE` | Voz neural PT-BR | `pt-BR-FranciscaNeural` |
| `PARLA_SPEAK_PROGRESS` | Fala as prosas durante o turno (não só a final) | `true` |
| `PARLA_NARRATE_TOOLS` | Anuncia uso de tools (Read/Edit/Bash/MCP) | `false` |
| `PARLA_VERBOSITY` | `quiet` (só resposta), `normal`, `verbose` | `normal` |
| `PARLA_SPEAK_NOTIFICATIONS` | Fala os pedidos de permissão | `true` |
| `PARLA_VOICE_PER_PROJECT` | Voz distinta por projeto | `true` |
| `PARLA_ANNOUNCE_PROJECT` | Diz "Em &lt;projeto&gt;" ao trocar de projeto | `true` |
| `PARLA_VOICE_MAP` | Fixa vozes por projeto: `pasta:voz,...` | (vazio) |
| `PARLA_DAEMON_PORT` | Porta do daemon | `8888` |

Vozes PT-BR disponíveis: `pt-BR-FranciscaNeural`, `pt-BR-AntonioNeural`,
`pt-BR-ThalitaNeural`. Para listar todas:

```bash
edge-tts --list-voices    # filtre por pt-BR
```

O que o parla **sempre** fala: a resposta do Claude, skills, slash commands,
subagentes (início/fim) e pedidos de permissão. O uso de ferramentas comuns
(ler/editar/rodar) fica silencioso por padrão — ligue com `PARLA_NARRATE_TOOLS=true`.

---

## Vários projetos ao mesmo tempo

Registre os hooks com `--global` e deixe **um** daemon rodando. Ele atende todas
as suas sessões do Claude Code: cada projeto ganha uma voz distinta e, quando o
projeto muda, ele anuncia "Em &lt;projeto&gt;". As falas nunca se sobrepõem — saem
em fila, uma de cada vez, na ordem em que chegam.

Para fixar a voz de um projeto, use o mapa no `.env`:

```bash
PARLA_VOICE_MAP=nexinvoice:pt-BR-FranciscaNeural,mutuus:pt-BR-ThalitaNeural
```

---

## Problemas comuns

- **`parla` não é reconhecido** — use `python -m parla` (ou `python3 -m parla`).
- **Mudo dentro do VS Code (Windows)** — o editor pode estar com o ambiente
  antigo; feche e reabra por completo. Os hooks usam o caminho absoluto do
  Python, então normalmente funcionam mesmo assim.
- **Erro de áudio / PortAudio** — Ubuntu: `sudo apt install libportaudio2`;
  macOS: `brew install portaudio`.
- **Não fala nada** — confirme que o daemon (`parla listen`) está rodando e que
  os hooks foram registrados (`install-hooks`) no projeto onde você abriu o
  `claude`.

---

## Modo conversa (opcional)

Além do sidecar, o parla tem um modo de conversa por voz bidirecional
(`parla call`), em que ele captura o microfone, transcreve e responde falando.
Requer o extra de transcrição:

```bash
pip install -e ".[local]"   # Whisper local, offline
parla call
```

Este modo é secundário — o foco do parla é o `listen`.
