// Operit 1 can own an entire queue. Operit 2 plays one VFS file at a time.
async function playFavoriteQueue(music, queue) {
  if (typeof music.playQueue === "function") return music.playQueue(queue);
  if (typeof music.play !== "function") throw new Error("当前 Operit 宿主没有音频播放接口");

  const item = queue.items[queue.startIndex];
  const source = item.source.replace(/^\/storage\/emulated\/0\//, "/sdcard/");
  return music.play({
    source, sourceType: item.sourceType, title: item.title, artist: item.artist,
    loop: false, startPositionMs: queue.startPositionMs
  });
}

// Build 60 on Apple can keep reporting "playing" at the end of the file.
function finishedSingleTrack(music, status) {
  return typeof music.playQueue !== "function" && status && status.state === "playing" &&
    Number(status.durationMs) > 0 && Number(status.positionMs) >= Number(status.durationMs);
}
