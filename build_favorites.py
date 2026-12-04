"""Build the Voice Favorites 0.5.6 UI compatibility package for Operit2."""
import argparse
import hashlib
import io
import urllib.request
import zipfile
from pathlib import Path

URL = (
    "https://github.com/cyoooli/OperitForge/releases/download/"
    "package-com-operit-voice-favorites-v0.5.6/com-operit-voice-favorites-v0.5.6.toolpkg"
)
SHA256 = "a4b4c73067fbf2027b66f71a0765b34226d84bf28b3c179dcb86c91814831870"
UI = "voice_favorites_split/dist/ui/index.ui.js"
CONTROLLER = "voice_favorites_split/dist/player_controller.js"
WEB = "voice_favorites_split/resources/webview/"

# Only the host's specific pre-execution lookup error selects the local path.
# Permission, validation and backend failures retain the host's original result.
DISPATCHER = """
var favoriteUiActions = require("../tools.js");
function missingFavoriteTool(error, fullName) {
  var message = String(error && error.message || error);
  if (message.indexOf("Error: ") === 0) message = message.slice(7);
  var prefix = "Tool not found: " + fullName;
  return message === prefix || message.indexOf(prefix + ". ") === 0;
}
async function callFavoritesUiAction(ctx, fullName, params) {
  if (!Object.prototype.hasOwnProperty.call(VOICE_FAVORITES_ALLOWED_TOOLS, fullName)) {
    return {success: false, error: "收藏夹页面不支持这项操作", tool_name: fullName};
  }
  if (typeof ctx.callTool === "function") {
    try {
      var result = await ctx.callTool(fullName, params || {});
      if (!(result && result.success === false && missingFavoriteTool(result.error, fullName))) {
        return result;
      }
    } catch (error) {
      if (!missingFavoriteTool(error, fullName)) throw error;
    }
  }
  var name = getVoiceFavoritesShortToolName(fullName);
  if (!Object.prototype.hasOwnProperty.call(favoriteUiActions, name) ||
      typeof favoriteUiActions[name] !== "function") {
    return {success: false, error: "收藏夹缺少对应方法", tool_name: fullName};
  }
  try {
    return await favoriteUiActions[name](params || {});
  } catch (error) {
    return {success: false, error: String(error), tool_name: fullName};
  }
}
"""


def patch_ui(source):
    start = source.index("function callVoiceFavoritesToolWithFallback(")
    end = source.index("function resolveVoiceFavoritesPathname(", start)
    source = source[:start] + DISPATCHER + "\n" + source[end:]
    replacements = {
        "normalize(await ctx.callTool(full,params||{}))":
            "normalize(await callFavoritesUiAction(ctx,full,params))",
        "return callVoiceFavoritesToolWithFallback(ctx, normalized.toolName, normalized.params, normalized.rawToolName);":
            """return callFavoritesUiAction(ctx, normalized.toolName, normalized.params)
        .then(serializeVoiceFavoritesToolResult, function(error) {
          return serializeVoiceFavoritesToolResult({success: false, error: String(error), tool_name: normalized.toolName});
        });""",
    }
    for old, new in replacements.items():
        if source.count(old) != 1:
            raise ValueError("收藏夹页面与已验证版本不一致")
        source = source.replace(old, new)
    return source


def replace_once(source, old, new):
    if source.count(old) != 1:
        raise ValueError("收藏夹播放器与已验证版本不一致")
    return source.replace(old, new)


def patch_controller(source):
    source = replace_once(source, "await host().playQueue(queue)", "await playFavoriteQueue(host(),queue)")
    source = replace_once(source, 'if(raw&&(raw.state==="ended"||raw.state==="stopped")',
                          'if(raw&&(raw.state==="ended"||raw.state==="stopped"||finishedSingleTrack(host(),raw))')
    source = replace_once(source, 'if(r.stopped){session.state="stopped";handledTerminal=true;',
                          'if(r.stopped){if(typeof host().playQueue!=="function")await host().stop();'
                          'session.state="stopped";handledTerminal=true;')
    return source + "\n" + Path(__file__).with_name("favorite_playback.js").read_text(encoding="utf-8")


def patch_player_page(source):
    return replace_once(source, '<p id="playerBarTitle"', '<p id="playerError" role="alert" hidden></p>\n      <p id="playerBarTitle"')


def patch_player_script(source):
    source = replace_once(source, 'var previousPlayingId = state.playingId;',
                          "var errorLabel = $('playerError');\n    errorLabel.hidden = true;\n    var previousPlayingId = state.playingId;")
    for message in ['(result && (result.error || result.message)) || "播放启动失败"',
                    '"播放启动出错：" + String(error && error.message ? error.message : error)']:
        source = replace_once(source, "setPlaybackStatus(" + message + ");",
                              "errorLabel.textContent = " + message + ";\n      errorLabel.hidden = false;")
    return source


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("original", type=Path, nargs="?")
    parser.add_argument("output", type=Path, nargs="?", default=Path("voice-favorites-operit2.toolpkg"))
    args = parser.parse_args()
    if args.original:
        data = args.original.read_bytes()
    else:
        request = urllib.request.Request(URL, headers={"User-Agent": "Operit-Favorites-Builder"})
        with urllib.request.urlopen(request, timeout=45) as response:
            data = response.read()
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise ValueError("原版安装包的 SHA-256 校验失败")
    buffer = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as original, zipfile.ZipFile(buffer, "w") as patched:
        for item in original.infolist():
            content = original.read(item)
            if item.filename == UI:
                content = patch_ui(content.decode("utf-8")).encode("utf-8")
            elif item.filename == CONTROLLER:
                content = patch_controller(content.decode("utf-8")).encode("utf-8")
            elif item.filename == WEB + "voice_favorites_app.html":
                content = patch_player_page(content.decode("utf-8")).encode("utf-8")
            elif item.filename == WEB + "voice_favorites_console.js":
                content = patch_player_script(content.decode("utf-8")).encode("utf-8")
            patched.writestr(item, content)
    payload = buffer.getvalue()
    if not args.output.exists() or args.output.read_bytes() != payload:
        with args.output.open("xb") as out:
            out.write(payload)
    print(args.output)


if __name__ == "__main__":
    main()
