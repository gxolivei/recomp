# Mantém a distro WSL viva (e com ela o serviço recomp) enquanto o Windows estiver logado.
# Registrar no Agendador de Tarefas "Ao fazer logon": ver docs/academia.md.
# A distro é a que roda o recomp (veja com `wsl -l -v`); troque com -Distro "Nome".
param([string]$Distro = "Ubuntu-24.04")
Start-Process -WindowStyle Hidden -FilePath "wsl.exe" -ArgumentList "-d",$Distro,"--exec","sleep","infinity"
