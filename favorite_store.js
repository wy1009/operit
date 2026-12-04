// Keep the shared v5 document and existing user edits when the sender appends a voice.
const favoriteSnapshots = new WeakMap();
let favoriteSaves = Promise.resolve();

async function currentFavoriteText() {
  const files = Tools.Files;
  if ((await files.exists(VOICE_FAVORITES_DATA_FILE)).exists) {
    return (await files.read({path: VOICE_FAVORITES_DATA_FILE})).content;
  }
  if ((await files.exists(VOICE_FAVORITES_DATA_FILE + ".stable.bak")).exists) {
    throw new Error("请先打开收藏夹恢复已有收藏");
  }
  return null;
}

async function vfRead() {
  const text = await currentFavoriteText();
  const data = text === null ? vfEmpty() : JSON.parse(text);
  if (!data || Number(data.version) !== 5 || !Array.isArray(data.items) ||
      !Array.isArray(data.groups) || !Array.isArray(data.ungrouped_member_ids)) {
    throw new Error("请先打开收藏夹检查资料格式");
  }
  favoriteSnapshots.set(data, text);
  return data;
}

async function vfWrite(data) {
  const path = VOICE_FAVORITES_DATA_FILE, files = Tools.Files;
  const temp = path + "." + Date.now() + "-" + Math.random().toString(36).slice(2) + ".tmp";
  const previous = favoriteSnapshots.get(data);
  data.revision = Number(data.revision || 0) + 1;
  data.updated_at = new Date().toISOString();
  const updated = JSON.stringify(data, null, 2);
  await prepareVoiceDirectory(VOICE_FAVORITES_DATA_DIR);
  try {
    checkFileResult(await files.write(temp, updated, false));
    if ((await files.read({path: temp})).content !== updated) throw new Error("收藏写入不完整");
    if (await currentFavoriteText() !== previous) throw new Error("收藏已更新，请重试");
    if (previous !== null) checkFileResult(await files.copy(path, path + ".stable.bak", false));
    checkFileResult(await files.move(temp, path));
  } finally {
    try {
      if ((await files.exists(temp)).exists) await files.deleteFile(temp);
    } catch (_) {}
  }
}

function saveFavoriteInOrder(params, voice) {
  const next = favoriteSaves.then(() => saveVoiceBarFavorite(params, voice));
  favoriteSaves = next.catch(() => {});
  return next;
}

function sameFavorite(items, voice) {
  const canonical = path => String(path || "").replace(/^\/storage\/emulated\/0\//, "/sdcard/");
  return items.find(item => canonical(item.audio_path) === canonical(voice.audio_path) &&
    item.text === voice.text && (item.group_id || "") === voice.group_id);
}
