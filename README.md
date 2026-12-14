# recomp

> **English summary.** recomp is a personal body-recomposition tracker: you lose fat and gain muscle, and Claude is
> the interface. You send Claude photos of food labels, your morning weight, Apple Health screenshots and your
> workout plan; it records everything in a local SQLite database and answers with what to eat and lift next.
> There is a dashboard on your PC and a workout app for the iPhone, reached over your own Tailscale network.
> The database and the apps run on your machine. The interface is in Brazilian Portuguese; Claude replies in the language you
> write to it (set yours in `CLAUDE.local.md`).
> Requirements: Linux or WSL2, Python 3.10+, Claude Code with your own Claude account, and Tailscale for the iPhone.

O recomp acompanha uma **recomposição corporal**: perder gordura e ganhar massa magra ao mesmo tempo. Você
conversa com o Claude, e ele registra e analisa tudo. Ele lê:
- o rótulo de um alimento;
- o peso da manhã;
- um print do Apple Health;
- uma prescrição;
- a ficha da academia.

Sobre esses dados, ele diz quanto falta de proteína e de calorias no dia, o que comer com o que há em casa, a carga
da próxima série e como está a tendência de gordura e de músculo.

São três partes:

| Parte | Onde | Para quê |
|---|---|---|
| **Claude Code** | terminal do PC, na pasta do projeto | a conversa: você manda fotos e mensagens, ele registra e responde |
| **Dashboard** | navegador do PC, `http://localhost:8765` | peso, proteína, kcal, sono, composição corporal, força, estoque, o que fazer agora |
| **App da academia** | iPhone, pelo Tailscale | o treino do dia, a carga de cada série, o descanso, as fichas, os recordes, um chat com o Claude |

Tudo roda no seu PC, num banco SQLite em `data/`. Não existe servidor na nuvem.

---

## 1. Pré-requisitos

- **Linux ou Windows com WSL2.** O app do iPhone precisa do systemd ligado. No WSL, ponha em `/etc/wsl.conf`:
  ```ini
  [boot]
  systemd=true
  ```
  Depois rode `wsl --shutdown` no PowerShell. No macOS, o recomp não foi testado.
- **Python 3.10 ou mais novo.** Só a biblioteca padrão: não há `pip install`.
- **Claude Code**, com a sua conta do Claude (seção 8).
- **Para o iPhone:** o Tailscale no PC e no iPhone, com a mesma conta.

## 2. Instalação

```bash
git clone https://github.com/<você>/recomp.git
cd recomp
python3 -m unittest discover -s tests     # confere que tudo funciona aqui
python3 -m recomp serve                   # dashboard em http://localhost:8765 (Ctrl+C para parar)
```

O banco (`data/recomp.db`) é criado no primeiro uso. A pasta `data/` fica fora do git, e é nela que moram os seus
dados.

## 3. Configuração

### `CLAUDE.local.md`: quem você é

O `CLAUDE.md` traz as regras de como o Claude opera o recomp. O que é seu vai em `CLAUDE.local.md`, na raiz do
projeto. O git ignora esse arquivo, e o Claude Code lê os dois. Modelo para começar:

```markdown
# O que é meu (local, fora do git)

Sou <nome>, <idade> anos, <altura>. Quero <objetivo>. Treino <dias/horário>.
Responda em pt-BR, curto.

## Rotina por padrão
- Café da manhã fixo: <ex.: shake de whey 30 g + 2 bananas>. Conta como consumido sem eu avisar.
- Suplementos diários: <ex.: creatina 5 g>.
- Não sugira mudar: <o que for intocável>.

## Saúde
- Protocolo: <medicamentos/suplementos com intervalo, se houver>.
- Médico/nutricionista: <nome>. As metas que o Claude propõe são estimativas; eles são a autoridade.
- Achados de exame já avaliados como OK: <lista, para o Claude não reabrir>.
```

### `data/config.json` (opcional)

```json
{"fuso": "America/Sao_Paulo", "avaliador": "Dra. Ana"}
```

- `fuso` decide o que é "hoje". O padrão é `America/Sao_Paulo`.
- `avaliador` é o nome de quem faz as suas avaliações físicas. Ele aparece ao lado delas no dashboard e no app.

## 4. Primeiro uso: os seus dados

Há dois caminhos, e você pode usar os dois.

- **Pela conversa (o normal).** Abra o Claude Code na pasta (`claude`) e mande, por exemplo:
  - "estes são os meus produtos" e as fotos dos rótulos;
  - "tenho 12 ovos e 2 potes de whey";
  - "minha meta é 2 g/kg de proteína";
  - a foto da sua ficha de treino;
  - o PDF de uma avaliação.

  Ele cadastra tudo com `python3 -m recomp`.
- **Com os exemplos.** `exemplos/` tem produtos, rotina, metas, máquinas, três fichas e um protocolo, todos
  fictícios:
  ```bash
  for f in exemplos/*.json; do python3 -m recomp importar "$f"; done
  ```
  Depois troque pelo que é seu: `python3 -m recomp list produto`, depois `edit` e `rm`.

### A ficha de treino

O app monta o treino do dia a partir de uma **ficha**: os exercícios, a ordem, as séries e, se quiser, a carga
inicial de cada um. Há três jeitos de criar as fichas:
- **No app:** na primeira abertura, escolha "Fotografar minha ficha" (o Claude lê a foto) ou "Montar à mão". Depois,
  use Treinos › Novo treino ou Treinos › (um treino) › Editar ficha.
- **Pela conversa:** mande a foto da ficha ao Claude.
- **Pela linha de comando:**
  ```bash
  python3 -m recomp add exercicio '{"nome": "Supino inclinado (halteres)", "grupo": "Peito", "passo_kg": 2}'
  python3 -m recomp add ficha '{"treino": "D · Peito", "exercicios": [{"exercicio": "Supino inclinado (halteres)", "series": 4, "carga_kg": 16}]}'
  ```

A rotação dos treinos sai do histórico. Os treinos que nunca foram feitos entram na ordem em que as fichas foram
criadas. As cargas seguem a progressão: toda série vai até a falha, e o recomp calcula a próxima carga.

## 5. Uso diário

- **Converse com o Claude Code na pasta do projeto.** Mande o peso da manhã, fotos do que comeu e prints do Apple
  Health. A cada registro ele responde com o total do dia contra a meta, o que falta e como fechar com o que há em
  casa.
- **Abra o dashboard** em `http://localhost:8765`, com o `serve` rodando ou com o serviço da seção 6.
- **Na academia, use o app** no iPhone.

A linha de comando, para quando quiser fazer à mão (o Claude usa a mesma):

| Comando | O que faz |
|---|---|
| `python3 -m recomp add <tipo> '<json>'` | registra (`peso`, `refeicao`, `produto`, `treino`, `serie`, `ficha`, `exercicio`, `avaliacao`, `exame`, `protocolo`, `dose`, `meta`, `estoque`…) |
| `python3 -m recomp edit <tipo> <id> '<json>'`, `rm <tipo> <id>`, `list <tipo>` | corrige, apaga, lista |
| `python3 -m recomp importar arquivo.json` | vários registros de uma vez (formato dos `exemplos/`) |
| `python3 -m recomp resumo` | o dia: totais, metas, o que fazer agora |
| `python3 -m recomp progressao` | a próxima carga de cada exercício e o volume da semana |
| `python3 -m recomp projecao` | gordura e massa magra estimadas, com a faixa de incerteza |
| `python3 -m recomp estoque` | o que há em casa, quantos dias dura, a lista de compras |
| `python3 -m recomp apple-health exportar.xml` | importa sono, treinos e atividade de uma exportação do Apple Health |
| `python3 -m recomp serve` | dashboard (8765) e app da academia (8766) |

O `CLAUDE.md` explica cada tipo e as regras (fonte e confiança de cada número, estoque, treino).

## 6. O app da academia no iPhone

O app roda no seu PC, e o iPhone o acessa pelo **Tailscale**, uma rede privada entre os seus aparelhos. Ele não
fica exposto na internet. Passo a passo:

1. **Tailscale no PC (Linux ou WSL):**
   ```bash
   curl -fsSL https://tailscale.com/install.sh | sh
   sudo tailscale up
   sudo tailscale serve --bg --https=443 http://127.0.0.1:8766
   ```
   O `serve` publica a porta 8766 só para a sua rede (tailnet). **Nunca use `tailscale funnel`**: ele abriria o app
   para a internet. Se o Tailscale disser que o Serve não está ativo na sua rede, siga o link que ele mostrar e
   ative.
2. **O serviço**, que mantém o `serve` sempre rodando. Se o `serve` da seção 2 ainda estiver aberto, pare-o com
   Ctrl+C antes, porque os dois usam as mesmas portas:
   ```bash
   bash scripts/academia/setup.sh
   sudo loginctl enable-linger $USER     # o script imprime este comando
   ```
   O script instala o `recomp.service` (systemd do usuário) apontando para esta pasta. Ele também grava
   `data/academia.json` com o seu login e o nome do PC no Tailscale, e o servidor só atende esse login vindo desse
   endereço. Se você instalou o Tailscale depois de rodar o script, rode-o de novo (`--forcar` refaz o
   `academia.json`).
3. **Windows (só no WSL).** O WSL desliga quando nenhum terminal está aberto. Para mantê-lo vivo:
   - copie `scripts/academia/iniciar-wsl.ps1` para o Windows;
   - registre-o como tarefa "Ao fazer logon" no Agendador de Tarefas. Os detalhes estão em `docs/academia.md`, e o
     parâmetro `-Distro "<nome>"`, no fim dos argumentos da tarefa, escolhe a distro (veja `wsl -l -v`);
   - em Energia, ponha a suspensão em "Nunca" na tomada.
4. **iPhone:**
   - instale o Tailscale e entre com a mesma conta;
   - no Safari, abra `https://<nome-do-pc>.<sua-tailnet>.ts.net/app/` (o endereço está em `data/academia.json`);
   - toque em Compartilhar › **Adicionar à Tela de Início**.

Problemas comuns, como "PC desligado", "O PC recusou o envio" ou o chat sem resposta, estão em `docs/academia.md`.

## 7. Atualizar

```bash
git pull
python3 -m unittest discover -s tests
systemctl --user restart recomp     # se usa o serviço
```

No iPhone, feche o app por completo e abra de novo.

## 8. A conta do Claude

O recomp não tem uma IA própria. Ele usa o **Claude Code**, com a **sua** conta:

- **Instalação:** veja a [documentação do Claude Code](https://code.claude.com/docs/en/overview). Rode
  `claude` uma vez e faça login com uma das duas opções:
  - uma **assinatura do Claude (Pro ou Max)**, que usa os limites do seu plano;
  - uma **chave de API** da Anthropic, cobrada por uso no console.
- **A conversa no terminal:** quando você roda `claude` nesta pasta, ele lê o `CLAUDE.md` e o `CLAUDE.local.md` e
  opera o recomp por você.
- **O chat do app:** quando você escreve no chat do iPhone, o PC roda `claude -p` com a mesma conta logada. Ele roda
  restrito, e só pode:
  - usar `python3 -m recomp`;
  - ler arquivos (qualquer arquivo que o seu usuário consiga ler, não só os do projeto);
  - gravar as fotos enviadas.

  Ele responde na língua em que você escreve.

  Cada mensagem gasta do seu plano ou da sua API como qualquer conversa.
- **Sem conta:** o dashboard, o app e a linha de comando funcionam normalmente. Fica faltando só a parte da
  conversa: ler fotos, registrar por mensagem e o chat do app.

## 9. Privacidade

- **No seu PC:** o banco, as fotos guardadas, o dashboard e o app. O iPhone fala com o PC pela sua rede do
  Tailscale, criptografada e restrita à sua conta.
- **Na Anthropic:** o que você manda ao Claude (mensagens e fotos) e o que ele lê do seu banco para responder vão à
  Anthropic para serem processados, como em qualquer uso do Claude. Veja a política de privacidade do seu plano.
- **Mais ninguém:** nada é enviado a nenhum outro lugar.
- **O git:** `data/` e `CLAUDE.local.md` ficam fora dele. Se você publicar um fork, crie
  `data/termos-proibidos.txt` com o seu nome, médico, endereço etc., um termo por linha. O teste
  `test_sem_dados_pessoais` reprova se algum deles aparecer num arquivo do git, e também se algum peso ou medida
  de avaliação do seu banco aparecer escrito num deles.

## 10. Desenvolvimento

```bash
python3 -m unittest discover -s tests -v
```

| Pasta | O que tem |
|---|---|
| `recomp/` | o núcleo: registros, plano, progressão, projeção, estoque, servidor |
| `web/` | o dashboard |
| `web/app/` | o app da academia (PWA, sem build) |
| `scripts/academia/` | o serviço systemd e a tarefa do Windows |
| `exemplos/` | dados fictícios para começar |
| `tests/` | testes, só com a biblioteca padrão |

## Licença

MIT. Veja `LICENSE`.
