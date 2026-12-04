# Operit2 电子嘴巴 · ElevenLabs MP3 版

基于 Vael 发布的「AI 的电子嘴巴」0.5.5，适配 Operit2 2.0.0-preview.48（Build 60）的 ElevenLabs 发送流程。

导入构建出的 `voice-bar-elevenlabs-mp3.toolpkg`，启用「AI 的电子嘴巴」。这个安装包沿用原插件 ID 和设置路径。默认用 `voice_bar:say_fav` 发送并收藏语音，传 `text` 即可。省略标题时，收藏夹取正文开头作为标题。旧调用 `voice_bar:say` 也会自动收藏。用户明确要求仅发送时，可以调用 `voice_bar:say` 并传 `save_to_favorites: false`。

ElevenLabs 返回的 MP3 会先写入临时文件，核对字节数，再保存为语音气泡的播放文件。这条路径无需安装 FFmpeg。旧版如果只留下了按内容命名的原始 MP3，使用相同文字、音色和模型再发送时，新版会检查音频帧并尝试复用。旧版仅按自定义标题命名的原声缺少内容标识。

Operit2 使用结构化工具调用时，`package_proxy` 的参数示例为 `{"tool_name":"voice_bar:say_fav","params":{"text":"早上好。"}}`。模型在收到本次调用成功返回的 `voice_tag` 后把它贴到回复里。若 `params` 中出现 DSML 标签或空字符串，Operit 会在执行插件之前返回解析错误。气泡从音频元数据读取时长，文件无法加载时显示「音频不可用」。

## 构建

```sh
python3 build.py
```

Python 标准库会从作者的 GitHub Release 获取指定版本，校验 SHA-256，然后在当前目录生成安装包。也可以从已下载的原版构建。

```sh
python3 build.py original.toolpkg voice-bar-elevenlabs-mp3.toolpkg
```

构建无需账号或 API key。手机上的 ElevenLabs 凭据继续由 Operit 管理。

[Vael 的原版发布页](https://github.com/FrancisVael/OperitForge/releases/tag/package-com-operit-voice-bar-v0.5.5-four-provider-voice-library)

## 语音收藏夹

侧栏里的「语音收藏夹」由三杯雾和林屿的独立插件提供。若列表显示 `Tool not found: voice_favorites:list_favorites`，可以用下面的命令构建收藏夹 0.5.6 的兼容版。

```sh
python3 build_favorites.py
```

在 Operit2 中导入生成的 `voice-favorites-operit2.toolpkg`，重新打开「语音收藏夹」。页面照常请求宿主工具。宿主报告找不到对应方法时，页面会调用插件自带的同名实现，读取原有收藏。电子嘴巴的 `say_fav` 写入的记录会出现在这里。

点击已有收藏的播放键，页面会从原记录读取音频路径。Build 60 使用 `Tools.System.music.play` 播放本地文件，由收藏夹决定下一条。提供 `playQueue` 的宿主仍使用原有队列接口。启动播放失败时，原因显示在底部播放器里。

[语音收藏夹原版发布页](https://github.com/cyoooli/OperitForge/releases/tag/package-com-operit-voice-favorites-v0.5.6)
