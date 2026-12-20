# HomePod Cast — Guide · 使用须知

[← Back to README](../README.md) · [English](#english) · [中文](#中文) · [Privacy · 隐私](#privacy--隐私) · [Build from source](#build-from-source)

---

## English

![How to use HomePod Cast](usage-en.png)

- **First run** — the exe is not code-signed, so Windows SmartScreen may ask: *More info → Run anyway*.
- **HomePod access** — Home app → Home Settings → Speakers & TV → *Anyone on the Same Network*, no password.
- **Firewall** — allow the app on private networks when Windows asks. A red dot means a HomePod cannot reach your PC.
- **Which speaker is which** — **♪** next to a channel plays a short test sound on that HomePod, before or while streaming.
- **Latency** — AirPlay needs a buffer. *Auto* keeps it as small as your Wi‑Fi allows, about 150 ms in total: fine for music and video, too slow for games.
- **Quad** — separate rear channels need a 5.1 or 7.1 Windows output device. With a stereo source the rear speakers repeat the front ones.
- **Play on HomePod only** is on by default. Expand **Settings** and look under **Output** to change it. During streaming, the app lowers application channels on the selected output to near silence. Windows keeps control of the taskbar volume and mute. Your volume keys still adjust the stream.
- **Restoring local sound** — turn the switch off, stop streaming or quit from the tray. Closing the window keeps streaming. If the app exits unexpectedly, reopen it with the affected players running to restore their channel levels. If your audio driver cannot separate the sound, turn the switch off and lower the physical speaker volume.
- **Sound Glow** — enable it in the Home app on a compatible HomePod running [software 27.2 or later](https://support.apple.com/en-us/108045). HomePod Cast automatically shares available track information and cover art by default. The speaker controls the light effect. Some players and receivers may not provide or display artwork.
- **Brief gaps** — Auto filters isolated ping spikes and changes the buffer gradually. To compare against a fixed setting, stop and select 80 ms, or 150 ms on a busy network. More buffer adds delay.
- **Dropouts** — a HomePod that loses the connection is reconnected on its own while the others keep playing. One that another device has started playing to is left alone until it is free. With *Dropout* switched off in Settings, the stream stops instead when a HomePod is lost.
- **Tray** — click the icon for quick settings and choose *Show window* to return. Right-click to quit. Starting a second copy brings back the running one.
- **Stream when I sign in to Windows** is on by default for new installations. Turn it off under **Settings → Startup**. The app remembers your choice across launches and upgrades. At sign-in it opens in the tray and resumes only when the saved Windows output and every saved speaker match. After changing devices, select them and start streaming once.
- **Updates** — at launch, and when you click the version in Settings, the app asks GitHub for the latest release. A newer one shows next to the version as an orange arrow: click it and the app downloads that release from GitHub, puts it in its own place and restarts, picking the stream up again. Nothing else is sent.
- Tested with HomePod mini on Windows 11.

---

## 中文

![HomePod Cast 使用方法](usage-zh.png)

- **首次运行** — exe 没有代码签名，Windows SmartScreen 可能会拦截：*更多信息 → 仍要运行*。
- **HomePod 权限** — “家庭”App → 家庭设置 → 扬声器与电视 → *同一网络上的任何人*，不设密码。
- **防火墙** — Windows 询问时允许本程序使用专用网络。圆点变红表示 HomePod 连不回电脑。
- **分清每台音箱** — 声道旁的 **♪** 会让那台 HomePod 响一声测试音，串流前、串流中都能用。
- **延迟** — AirPlay 必须有缓冲。*自动*档会按 Wi‑Fi 状况把它压到最小，总延迟约 150 ms：听音乐、看视频没问题，不适合游戏。
- **四声道** — 独立的后置声道需要把 Windows 输出设备配置成 5.1 或 7.1。音源是立体声时，后置会重复前置。
- **仅 HomePod 播放**默认开启。展开主窗口的**设置**，在**输出**一行切换。串流时，程序会把所选输出设备上各应用的声道音量临时降到接近无声，保留 Windows 主音量和静音状态。音量键仍可调节串流音量。
- **恢复电脑声音**时，关闭开关、停止串流或从托盘退出即可。关闭窗口会继续串流。若程序异常退出，请先打开受影响的播放器，再重新启动 HomePod Cast 以恢复声道音量。如果驱动不支持声音分离，请关闭开关并调低实体音箱音量。
- **声音光晕**需要在“家庭”App 中为支持的音箱开启，并使用 [HomePod 软件 27.2 或更高版本](https://support.apple.com/zh-cn/108045)。程序默认自动同步 Windows 播放器提供的曲名、歌手、专辑和封面。灯效由音箱决定，部分播放器和音箱可能不支持。
- **偶发卡顿**时，自动缓冲会过滤偶发的网络延迟尖峰并逐步调整。若想对比，先停止串流，将缓冲改为固定 80 ms，网络繁忙时可试 150 ms。缓冲越大，播放延迟越高。
- **断线** — 掉线的 HomePod 会自动重连，其余音箱照常播放。被其他设备占用的音箱不会被抢回来，空闲后才重连。在设置里关掉*断线*后，有音箱掉线时改为直接停止串流。
- **托盘**图标单击打开快速设置，可选择“显示窗口”，右键可以退出。再次启动程序会调出正在运行的窗口。
- **登录 Windows 后自动串流**在首次使用时默认开启。可在**设置 → 自启**中关闭，重启和升级都会保留你的选择。登录后程序在托盘启动，只有上次的音源和每台音箱都匹配时才恢复串流。更换设备后请手动选好并开始一次。
- **更新** — 启动时、以及点设置里的版本号时，向 GitHub 查询最新版本。有新版时，版本号旁边出现橙色箭头：点一下，程序会从 GitHub 下载新版、替换自己并重新启动，串流也会接着继续。不发送其他任何信息。
- 已在 Windows 11 上用 HomePod mini 测试。

---

## Privacy · 隐私

By default, selected speakers also receive available track information and cover art. The app reads them locally from Windows during streaming. It does not upload them to a lookup service or save them to disk. A prior opt-out is preserved.

默认情况下，所选音箱也会收到可用的曲目信息与封面。程序在串流时从 Windows 本地读取，不会上传到查询服务或写入磁盘。此前手动关闭过封面同步的用户会保留原设置。

HomePod Cast collects nothing and has no account, analytics or telemetry. Your audio goes only to the speakers you pick, on your own network. The only connections it makes beyond that are to GitHub: a request to `api.github.com` at launch, or when you click the version, to look up the latest release, and the download of that release when you choose to update. Like any web request they show GitHub your IP address.

HomePod Cast 不收集任何数据，没有账号、统计或遥测。音频只发送到你在局域网里选中的音箱。除此之外，它只连接 GitHub：启动时或点版本号时向 `api.github.com` 查询最新版本，以及在你选择更新时下载新版。和任何网络请求一样，GitHub 会看到你的 IP 地址。

---

## Build from source

Windows 10/11, Python 3.12.

```powershell
pip install -r requirements.txt
python -m unittest discover -s tests
python app.py     # run
.\build.ps1       # build dist\HomePodCast.exe
```

`engine.py` captures, routes and streams; `app.py` is the window and `tray.py` its icon in the notification area. `--autostart` starts streaming with the last setup, `--minimized` starts with only that icon showing.

Releases are built by [GitHub Actions](../.github/workflows/build.yml), not on a developer's machine: set `VERSION` in `app.py`, push, then push the tag `v` + that version. The workflow builds the exe, stamps the version into it and attaches it to a draft release.

## Credits

Built on [pyatv](https://github.com/postlund/pyatv), [SoundCard](https://github.com/bastibe/SoundCard) and [CustomTkinter](https://github.com/TomSchimansky/CustomTkinter). Not affiliated with Apple; HomePod and AirPlay are trademarks of Apple Inc.
