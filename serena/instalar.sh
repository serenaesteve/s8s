#!/usr/bin/env bash
# Instala serena (el agente de s8s) para tu usuario: sin sudo, en ~/.local/share/serena.
#   curl -fsSL __S8S__/serena/instalar.sh | bash
set -euo pipefail

S8S="__S8S__"
DESTINO="$HOME/.local/share/serena"
BIN="$HOME/.local/bin"

echo "Instalando serena desde $S8S…"
command -v python3 >/dev/null || { echo "Hace falta python3."; exit 1; }
mkdir -p "$DESTINO" "$BIN" "$HOME/.config/autostart" "$HOME/.local/share/applications"
curl -fsSL "$S8S/serena/serena.py" -o "$DESTINO/serena.py"
chmod 700 "$DESTINO/serena.py"
mkdir -p "$HOME/.config/serena" && chmod 700 "$HOME/.config/serena"
curl -fsSL "$S8S/serena/serena.png" -o "$HOME/.config/serena/serena.png" || true

cat > "$BIN/serena" <<FIN
#!/usr/bin/env bash
exec python3 "$DESTINO/serena.py" "\$@"
FIN
chmod 755 "$BIN/serena"

ESCRITORIO="[Desktop Entry]
Type=Application
Name=serena
Comment=Tu agente personal de s8s
Exec=$BIN/serena
Icon=$HOME/.config/serena/serena.png
Terminal=false
Categories=Utility;
X-GNOME-Autostart-enabled=true"
echo "$ESCRITORIO" > "$HOME/.config/autostart/serena.desktop"
echo "$ESCRITORIO" > "$HOME/.local/share/applications/serena.desktop"

# Lo que hace falta para la bandeja y las preguntas (Ubuntu ya trae casi todo)
FALTA=()
python3 -c "import gi; gi.require_version('Gtk','3.0'); from gi.repository import Gtk" 2>/dev/null || FALTA+=(python3-gi gir1.2-gtk-3.0)
python3 -c "import gi; gi.require_version('AyatanaAppIndicator3','0.1')" 2>/dev/null || FALTA+=(gir1.2-ayatanaappindicator3-0.1)
command -v notify-send >/dev/null || FALTA+=(libnotify-bin)
if [ -n "${WAYLAND_DISPLAY:-}" ]; then command -v wl-copy >/dev/null || FALTA+=(wl-clipboard); else command -v xclip >/dev/null || FALTA+=(xclip); fi
command -v gnome-screenshot >/dev/null || command -v grim >/dev/null || command -v scrot >/dev/null || FALTA+=(gnome-screenshot)

echo
echo "serena está en $DESTINO y la orden «serena» en $BIN."
if [ ${#FALTA[@]} -gt 0 ]; then
  echo "Para el icono de la bandeja, los avisos, el portapapeles y las capturas, instala:"
  echo "    sudo apt install ${FALTA[*]}"
  echo "(Si usas GNOME, la bandeja necesita la extensión «AppIndicator», que Ubuntu ya trae activada.)"
fi
case ":$PATH:" in *":$BIN:"*) ;; *) echo "Añade $BIN a tu PATH o usa $BIN/serena.";; esac
echo
echo "Ahora, en s8s → Ordenadores → «Pedir código», y aquí:"
echo "    serena emparejar $S8S CÓDIGO"
echo "Después arráncala con «serena» (también arranca sola al iniciar sesión)."
