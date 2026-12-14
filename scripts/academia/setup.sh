#!/usr/bin/env bash
# Configura o serviço do app da academia. Rode no WSL: bash scripts/academia/setup.sh [--forcar]
# Não instala nada e não usa sudo: imprime os comandos que dependem disso.
# Continua depois de uma falha e sai com código 1 no fim, para o problema não passar batido.
set -euo pipefail

forcar=0
[[ "${1:-}" == "--forcar" ]] && forcar=1
falhou=0

raiz="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
unidade_dir="$HOME/.config/systemd/user"

echo "== Serviço systemd (usuário)"
mkdir -p "$unidade_dir/recomp.service.d"
# a unidade roda a partir de onde o repositório está (o clone pode estar em qualquer pasta)
sed "s|^WorkingDirectory=.*|WorkingDirectory=$raiz|" "$raiz/scripts/academia/recomp.service" > "$unidade_dir/recomp.service"

# O serviço roda com PATH mínimo: fixa o binário do claude (chat do app).
if claude_bin="$(command -v claude 2>/dev/null)"; then
  cat > "$unidade_dir/recomp.service.d/claude.conf" <<CONF
[Service]
Environment=RECOMP_CLAUDE_BIN=$claude_bin
Environment=PATH=$(dirname "$claude_bin"):/usr/local/bin:/usr/bin:/bin
CONF
  echo "   claude: $claude_bin"
else
  rm -f "$unidade_dir/recomp.service.d/claude.conf"
  echo "   AVISO: 'claude' não encontrado no PATH; o chat do app ficará indisponível."
  echo "   Instale/ajuste o PATH e rode este script de novo."
fi

if systemctl --user daemon-reload && systemctl --user enable --now recomp.service; then
  systemctl --user --no-pager status recomp.service | head -5 || true
else
  falhou=1
  cat <<'MSG'
   ERRO: não consegui falar com o systemd do usuário (sem sessão D-Bus?).
   - Confirme em /etc/wsl.conf:  [boot]  systemd=true
   - No PowerShell: wsl --shutdown; depois abra um terminal WSL novo e rode este script de novo.
   Os passos abaixo continuam.
MSG
fi

echo
echo "== Linger (o serviço sobe sem sessão aberta). Precisa de sudo, rode você:"
if [[ "$(loginctl show-user "$USER" -p Linger --value 2>/dev/null || echo no)" == "yes" ]]; then
  echo "   já ativo"
else
  echo "   sudo loginctl enable-linger $USER"
fi

echo
echo "== Tailscale"
if ! command -v tailscale >/dev/null 2>&1; then
  cat <<'MSG'
   Tailscale não instalado. Rode você:
     curl -fsSL https://tailscale.com/install.sh | sh
     sudo tailscale up
     sudo tailscale serve --bg --https=443 http://127.0.0.1:8766
   Depois rode este script de novo para gravar data/academia.json.
MSG
  exit "$falhou"
fi

arq="$raiz/data/academia.json"
if [[ -e "$arq" && $forcar -eq 0 ]]; then
  echo "   $arq já existe (use --forcar para sobrescrever)"
else
  mkdir -p "$raiz/data"
  if ! status_json="$(tailscale status --json 2>/dev/null)"; then
    falhou=1
    echo "   ERRO: tailscale não está conectado. Rode: sudo tailscale up  (e este script de novo)"
  elif ! printf '%s' "$status_json" | python3 -c '
import json, sys
s = json.load(sys.stdin)
eu = s["Self"]
login = s["User"][str(eu["UserID"])]["LoginName"]
host = eu["DNSName"].rstrip(".")
json.dump({"login": login, "host": host}, open(sys.argv[1], "w"), indent=2)
print("   gravado", sys.argv[1], "->", login, host)
' "$arq"; then
    falhou=1
    echo "   ERRO: não consegui ler o status do tailscale (logado? rode: sudo tailscale up)"
  fi
fi
echo "   Se ainda não fez: sudo tailscale serve --bg --https=443 http://127.0.0.1:8766  (nunca funnel)"
echo "   Teste: curl -s http://127.0.0.1:8765/api/saude"
exit "$falhou"
