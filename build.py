#!/usr/bin/env python3
"""Build the ElevenLabs MP3 edition of Vael's voice_bar 0.5.5 with Python 3.
Usage: python3 build.py [original.toolpkg] [output.toolpkg]
With no arguments the original is downloaded from its publisher.
"""
import hashlib
import io
import json
import re
import sys
import urllib.request
import zipfile
from pathlib import Path

VERSION = "0.5.5-four-provider-voice-library"
RELEASE = "https://github.com/FrancisVael/OperitForge/releases/download"
URL = f"{RELEASE}/package-com-operit-voice-bar-v{VERSION}/com-operit-voice-bar-v{VERSION}.toolpkg"
DIGEST = "ff29435b9625ee3483a2711d81e3a22f2d43a769938aa63986545a2d8d16bf19"
MODULE = "dist/packages/voice_bar.js"
BUBBLE = "dist/ui/voice_bubble.ui.js"
SEND_DESCRIPTION = {
    "zh": '发送并收藏语音用 voice_bar:say_fav。若本轮提供 package_proxy，调用它，参数示例 {"tool_name":"voice_bar:say_fav","params":{"text":"早上好。"}}。把 text 换成要说的话，params 是 JSON 对象。只在本次工具成功返回 voice_tag 后，才原样独占一行贴出。收到 execution_id 就用 package_wait 等结果。失败时如实说明。用户明确要求仅发送时用 say 并传 save_to_favorites=false。',
    "en": 'Send and save speech with voice_bar:say_fav. When package_proxy is offered, call it with e.g. {"tool_name":"voice_bar:say_fav","params":{"text":"Good morning."}}. Replace text with the intended speech. params is a JSON object. Paste the exact voice_tag on its own line only after a successful result for this request. On execution_id use package_wait. Report failure if the call fails. For send-only requests use say with save_to_favorites=false.',
}
# Build 60 returns a Promise<FileContentData>. The resolved object contains
# content; the separate exists operation owns the exists flag.
CONFIG_READER = """
let voiceBarConfig = {};
let pendingConfigRead;
async function loadVoiceBarConfig() {
  if (pendingConfigRead) return pendingConfigRead;
  pendingConfigRead = (async () => {
    try {
      const file = await Tools.Files.read(VOICE_BAR_CONFIG_PATH);
      const config = JSON.parse(file.content);
      voiceBarConfig = config && typeof config === "object" && !Array.isArray(config) ? config : {};
    } catch (_) {
      voiceBarConfig = {};
    }
  })();
  try { await pendingConfigRead; } finally { pendingConfigRead = undefined; }
}
"""
# ElevenLabs is explicitly requested as 128 kb/s MP3. The existing voice
# bubble uses an HTML audio element and reads the actual media duration.
MP3_HELPERS = """
function elevenMp3Path(dir, title, hash) {
  const fileTitle = safeVoiceTitle(title);
  const name = (fileTitle || "v") + "_" + hash + ".mp3";
  return {mp3Path: dir + "/" + name, fileTitle, titled: Boolean(fileTitle)};
}

function isMp3(base64) {
  if (typeof base64 !== "string" || base64.length < 16) return false;
  const alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
  const size = Math.floor(base64.replace(/=+$/, "").length * 3 / 4);
  function byteAt(index) {
    const bit = index * 8;
    const pos = Math.floor(bit / 6);
    const left = alphabet.indexOf(base64[pos]);
    const right = alphabet.indexOf(base64[pos + 1]);
    if (left < 0 || right < 0) return -1;
    return ((left * 64 + right) >> (4 - bit % 6)) & 255;
  }
  let start = 0;
  if (base64.startsWith("SUQz")) {
    let tagSize = 0;
    for (let i = 6; i < 10; i++) {
      const b = byteAt(i);
      if (b < 0 || b >= 128) return false;
      tagSize = tagSize * 128 + b;
    }
    start = 10 + tagSize;
    if (byteAt(3) === 4 && (byteAt(5) & 16)) start += 10;
  }
  for (let i = start; i < Math.min(start + 1024, size - 3); i++) {
    if (byteAt(i) !== 255) continue;
    const flags = byteAt(i + 1), rate = byteAt(i + 2);
    if ((flags & 224) === 224 && (flags & 24) !== 8 && (flags & 6) === 2 &&
        rate >= 0 && (rate >> 4) !== 15 && (rate >> 4) !== 0 && (rate & 12) !== 12) return true;
  }
  return false;
}

async function resumeElevenMp3(dir, hash, finalPath) {
  // Only the untitled legacy filename includes the provider/text/voice/model hash.
  const raw = dir + "/v_" + hash + "_raw.mp3";
  if (!(await Tools.Files.exists(raw)).exists) return false;
  const data = (await Tools.Files.readBinary(raw)).contentBase64;
  if (!isMp3(data)) return false;
  await saveMp3(finalPath, data);
  return true;
}

function checkFileResult(result) {
  if (!result || result.successful !== true) {
    throw new Error(String(result && result.details || "file operation failed"));
  }
}

async function prepareVoiceDirectory(dir) {
  if (!(await Tools.Files.exists(dir)).exists) {
    const created = await Tools.Files.mkdir(dir, true);
    if (!created || !created.successful) {
      if (!(await Tools.Files.exists(dir)).exists) checkFileResult(created);
    }
  }
}

async function saveMp3(path, base64) {
  const expected = Math.floor(base64.length * 3 / 4) -
    (base64.endsWith("==") ? 2 : base64.endsWith("=") ? 1 : 0);
  const temp = path + "." + Date.now() + "-" + Math.random().toString(36).slice(2) + ".part";
  try {
    checkFileResult(await Tools.Files.writeBinary(temp, base64));
    const info = await Tools.Files.info(temp);
    if (!info.exists || info.size !== expected || expected <= 0) {
      throw new Error("incomplete MP3 write");
    }
    checkFileResult(await Tools.Files.move(temp, path));
  } finally {
    try {
      if ((await Tools.Files.exists(temp)).exists) await Tools.Files.deleteFile(temp);
    } catch (_) {}
  }
}

async function estimateMp3Duration(path, fallback) {
  try {
    const info = await Tools.Files.info(path);
    if (info.size > 0) return Math.max(0.1, info.size / 16000);
  } catch (_) {}
  return fallback;
}
"""
# Return only first-party error labels, provider error codes and categories.
# Provider bodies, request headers, environment dumps and stack traces stay private.
REPORTER = r"""
function voiceBarComplete(result) {
  if (!result || result.success !== false) return complete(result);
  const code = result.errorCode || "VOICE_BAR_FAILED";
  const parts = [code, result.error || "语音工具执行失败"];
  if (Number.isInteger(result.statusCode)) parts.push("HTTP " + result.statusCode);
  const detail = String(result.detail || "");
  if (code === "ELEVENLABS_API_ERROR") {
    try {
      const body = JSON.parse(result.raw || detail);
      const reason = body && body.detail && (body.detail.status || body.detail.code);
      if (typeof reason === "string" && /^[a-z][a-z0-9_]{0,62}$/.test(reason)) parts.push(reason);
    } catch (_) {}
  }
  if (/ffmpeg/i.test(detail)) parts.push("FFmpeg");
  if (/permission denied|read.only|access denied|operation not permitted/i.test(detail)) parts.push("文件访问受限");
  if (/not found|no such file/i.test(detail)) parts.push("找不到文件或程序");
  if (/timed?\s*out|timeout/i.test(detail)) parts.push("请求超时");
  if (/unavailable|unsupported|not supported/i.test(detail)) parts.push("当前宿主不支持这项操作");
  return complete({success: false, message: parts.join(" · ")});
}
"""


def patch_eleven_mp3(script):
    # Markers are checked against the pinned and digest-verified release.
    mkdir = "try{await Tools.Files.mkdir(_,!0)}catch(e){}"
    replacements = {
        mkdir: '''if(i==="elevenlabs"){
          try{await prepareVoiceDirectory(_)}catch(error){
            return r(errObj("AUDIO_DIRECTORY_FAILED","无法打开语音保存目录",String(error)));
          }
        }else ''' + mkdir,
        "l=await buildVoicePaths(_,u,d),E=l.wavPath":
            'l=i==="elevenlabs"?elevenMp3Path(_,u,d):await buildVoicePaths(_,u,d),E=l.mp3Path||l.wavPath',
        "if(!m){let e;if(e=": '''if(!m && i==="elevenlabs"){
          try{m=await resumeElevenMp3(_,d,E)}catch(error){
            return r(errObj("AUDIO_MP3_RESUME_FAILED","无法恢复已有的 MP3",String(error)));
          }
        }
        if(!m){let e;if(e=''',
        "if(e.audioUrl)try{": '''if(i==="elevenlabs"){
          if(!isMp3(e.audioBase64)) return r(errObj("INVALID_PROVIDER_MP3","ElevenLabs 返回的内容缺少 MP3 音频帧",""));
          try{await saveMp3(E,e.audioBase64)}catch(error){
            return r(errObj("AUDIO_MP3_WRITE_FAILED","MP3 文件未能完整保存",String(error)));
          }
        }else if(e.audioUrl)try{''',
        "S=await probeWavDuration(E,p)":
            'S=i==="elevenlabs"?await estimateMp3Duration(E,p):await probeWavDuration(E,p)',
    }
    for old, new in replacements.items():
        if script.count(old) != 1:
            raise ValueError("音频保存方式与已测试版本不同。")
        script = script.replace(old, new)
    return script + "\n" + MP3_HELPERS


def patch_default_favorites(script):
    header, body = script.split("*/", 1)
    metadata = json.loads(header.removeprefix("/* METADATA"))
    tools = {tool["name"]: tool for tool in metadata["tools"]}
    say, favorite = tools["say"], tools["say_fav"]
    metadata["description"] = SEND_DESCRIPTION
    metadata["tools"] = [favorite, say]
    favorite["description"]["zh"] = "默认使用本工具发送并收藏语音。" + favorite["description"]["zh"]
    favorite["description"]["en"] = "Default voice sender. " + favorite["description"]["en"]
    title = next(param for param in favorite["parameters"] if param["name"] == "title")
    title.update(required=False, description={"zh": "可选收藏标题，省略时取正文开头。", "en": "Optional title, defaults to the start of the text."})
    say["description"] = {"zh": "兼容的语音发送工具，默认收藏。明确要求仅发送时传 save_to_favorites=false。",
                          "en": "Compatible voice sender. Saves by default. Set save_to_favorites=false for send-only requests."}
    say["parameters"].append({"name": "save_to_favorites", "type": "boolean", "required": False,
                              "description": {"zh": "默认收藏。用户明确要求仅发送时填 false。", "en": "Defaults to true. Set false to send without saving."}})
    start = body.index("async function vfRead()")
    end = body.index("async function saveVoiceBarFavorite(", start)
    store = Path(__file__).with_name("favorite_store.js").read_text(encoding="utf-8")
    body = body[:start] + store + "\n" + body[end:]
    start = body.index('if(e=e||{},!String(e.title||"").trim())')
    body = body[:start] + "e=e||{};" + body[body.index("let t=null;", start):]
    replacements = {
        "async function say(e){": "async function say(e){if(!e || e.save_to_favorites!==false)return say_fav(e);",
        "o=await saveVoiceBarFavorite(e,t)": "o=await saveFavoriteInOrder(e,t)",
        "if(r.items.push(u),s)": "const existing=sameFavorite(r.items,u);if(existing)return existing;if(r.items.push(u),s)",
    }
    for old, new in replacements.items():
        if body.count(old) != 1:
            raise ValueError("收藏工具与已测试版本不同。")
        body = body.replace(old, new)
    return "/* METADATA\n" + json.dumps(metadata, ensure_ascii=False, indent=2) + "\n*/" + body


def patch_bubble(script):
    # The tag is authored in the conversation. Only the media element knows
    # whether its source loaded and what duration it can actually play.
    replacements = {
        'String(Math.round(t)),"&Prime;</div>"': '"…</div>"',
        '"var TD=",t.toFixed(1),";",': '',
        'd=a.duration||TD||1': 'd=a.duration||1',
        '"else du.textContent=fmt(TD);}"': '''"else du.textContent='…';if(a.error)unavailable();}"''',
        '''"function tg(){if(a.paused){"''': '''
            "function unavailable(){setIcon(false);du.textContent='音频不可用';}",
            "a.addEventListener('error',unavailable);upd();",
            "function tg(){if(a.paused){if(a.error)a.load();"''',
        'if(p&&p.then)p.then(function(){},function(){});':
            "if(p&&p.catch)p.catch(function(e){if(e.name==='NotAllowedError')du.textContent='请点播放';else if(e.name!=='AbortError')unavailable();});",
        'a.currentTime=rt*d;': 'if(isFinite(a.duration)&&a.duration>0)a.currentTime=rt*d;',
    }
    for old, new in replacements.items():
        expected = 2 if old == 'd=a.duration||TD||1' else 1
        if script.count(old) != expected:
            raise ValueError("语音气泡与已验证版本不一致")
        script = script.replace(old, new)
    return script


def main():
    if len(sys.argv) > 3:
        raise SystemExit(__doc__)
    if len(sys.argv) > 1:
        original = Path(sys.argv[1]).read_bytes()
    else:
        request = urllib.request.Request(URL, headers={"User-Agent": "voice-bar-diagnostics"})
        with urllib.request.urlopen(request, timeout=45) as response:
            original = response.read()
    if hashlib.sha256(original).hexdigest() != DIGEST:
        raise ValueError("文件与已验证的原版 0.5.5 不一致。请使用作者发布的对应版本。")
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("voice-bar-elevenlabs-mp3.toolpkg")
    patched = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(original)) as src, zipfile.ZipFile(patched, "w") as dest:
        for member in src.infolist():
            data = src.read(member)
            if member.filename == MODULE:
                script, count = re.subn(r"\bcomplete\(", "voiceBarComplete(", data.decode("utf-8"))
                if count != 7:
                    raise ValueError("工具出口与已测试版本不同。")
                script, readers = re.subn(r"let _voiceBarConfigCache=.*?(?=function getNested\()", CONFIG_READER, script, count=1, flags=re.S)
                getter = "getNested(loadVoiceBarConfig(),e)"
                before_provider = "const i=getProviderId();"
                if readers != 1 or script.count(getter) != 1 or script.count(before_provider) != 1:
                    raise ValueError("配置读取方式与已测试版本不同。")
                script = script.replace(getter, "getNested(voiceBarConfig,e)")
                script = script.replace(before_provider, "await loadVoiceBarConfig();" + before_provider)
                data = (patch_default_favorites(patch_eleven_mp3(script)) + "\n" + REPORTER + "\n").encode("utf-8")
            elif member.filename == BUBBLE:
                data = patch_bubble(data.decode("utf-8")).encode("utf-8")
            elif member.filename == "manifest.json":
                manifest = json.loads(data)
                manifest["subpackages"][0]["description"] = SEND_DESCRIPTION
                manifest["description"]["zh"] = manifest["description"]["zh"].replace("支持 voice_bar:say 与 voice_bar:say_fav（合成后自动写入语音收藏夹）。", "默认调用 voice_bar:say_fav，发送并收藏语音。")
                data = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")
            dest.writestr(member, data)
    if out.exists() and out.read_bytes() == patched.getvalue():
        print(out)
        return
    with out.open("xb") as dest:
        dest.write(patched.getvalue())
    print(out)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        sys.exit(f"生成失败：{exc}")
