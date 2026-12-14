# App da academia (iPhone)

O app roda no PC (Linux ou WSL) e o iPhone acessa pelo Tailscale: nada de funnel, só a sua tailnet.

## Configuração (uma vez)

1. **WSL: Tailscale.**
   ```bash
   curl -fsSL https://tailscale.com/install.sh | sh
   sudo tailscale up
   sudo tailscale serve --bg --https=443 http://127.0.0.1:8766
   ```
   O alvo é a porta 8766 (só aceita o seu login e o nome do PC). Nunca use `funnel`.
2. **WSL: serviço.** Requer systemd ligado em `/etc/wsl.conf` (`[boot]` `systemd=true`; depois `wsl --shutdown` no PowerShell). `bash scripts/academia/setup.sh` instala e liga o serviço `recomp`
   (`systemctl --user`) e grava `data/academia.json` (`login` e `host` do `tailscale status --json`).
   Ele imprime o comando do linger: `sudo loginctl enable-linger $USER`. Rode `setup.sh` de novo depois do Tailscale
   se ele avisou que não estava instalado. Para refazer o `academia.json`: `--forcar`.
3. **Windows: manter o WSL vivo.** Copie `scripts/academia/iniciar-wsl.ps1` para o Windows (ex.: `C:\Users\<você>\iniciar-wsl.ps1`) e registre:
   - Pela interface: Agendador de Tarefas › Criar Tarefa › Disparadores › Novo › "Ao fazer logon" › Ações › Novo › Programa `powershell.exe`, argumentos `-WindowStyle Hidden -ExecutionPolicy Bypass -File C:\Users\<você>\iniciar-wsl.ps1`.
     Se a sua distro não é `Ubuntu-24.04` (veja `wsl -l -v`), acrescente `-Distro "<nome>"` ao fim dos argumentos.
   - Ou no PowerShell (com outra distro, o mesmo `-Distro "<nome>"` no fim de `-Argument`):
     ```powershell
     Register-ScheduledTask -TaskName "Recomp WSL" -Trigger (New-ScheduledTaskTrigger -AtLogOn) -Action (New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-WindowStyle Hidden -ExecutionPolicy Bypass -File C:\Users\<você>\iniciar-wsl.ps1")
     ```
4. **Windows: suspensão.** Configurações › Sistema › Energia: suspender "Nunca" na tomada (ou no mínimo 2 h).
5. **iPhone.** Instale o app Tailscale e entre com a mesma conta. No Safari abra `https://<host>/app/` (o `host` está em `data/academia.json`), depois Compartilhar › Adicionar à Tela de Início.

Verificações:
- [ ] Feche todos os terminais, espere 10 min: `wsl -l -v` mostra a sua distro como Running.
- [ ] De outro aparelho na tailnet: `https://<host>/api/saude` responde.

## Dia a dia

Ligar o PC e entrar no Windows. O resto sobe sozinho. Abra o app na tela de início do iPhone.

## Se der problema

- Tela "PC desligado": o PC está desligado/suspenso ou o WSL parou. Entre no Windows e confira `wsl -l -v`.
- "O PC recusou o envio": `login` ou `host` errado em `data/academia.json` (rode `setup.sh --forcar`).
- Serviço: `systemctl --user status recomp` e `journalctl --user -u recomp -n 50`.
- No PC: `curl -s http://127.0.0.1:8765/api/saude`.
- "Chat não responde": o serviço usa PATH mínimo; `setup.sh` fixa o `claude` em `~/.config/systemd/user/recomp.service.d/claude.conf` (`RECOMP_CLAUDE_BIN`). Se mudou o `claude` de lugar, rode `setup.sh` de novo e `systemctl --user restart recomp`. O script avisa se não achar o `claude`.
- Tailscale serve: `tailscale serve status` deve apontar para `http://127.0.0.1:8766`.

## Privacidade

O banco e o app ficam no PC, e o iPhone acessa pelo Tailscale (criptografado, só a sua conta). O chat do app roda
`claude -p` com a sua conta do Claude, restrito a `python3 -m recomp`, a ler arquivos (qualquer um que o seu usuário
leia) e a gravar as fotos enviadas. O que vai ao Claude (mensagens, fotos e o que ele lê do banco) é processado pela
Anthropic; nada vai a mais ninguém. Veja a seção Privacidade do README.

## Limitações conhecidas

- Editar uma série enquanto o envio dela está em andamento pode não valer.
- O stream do chat não retoma depois de uma queda: reenvie a mensagem.
- Vários dias offline deslocam a previsão um passo; o seletor de treino corrige.
