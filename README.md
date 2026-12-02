# BiliParser · B 站视频解析

粘贴链接即可提取 B 站视频字幕：**官方 AI 字幕优先，无字幕时自动本地语音转写**。登录只需扫码一次，之后自动复用。

## 一、工作流

```
粘贴链接
   │
   ▼
解析 BV 号 ──► 拉取视频信息（标题 / UP / 时长 / cid）
   │
   ▼
检查登录态 ──► 已登录：静默复用
   │           未登录：弹出 Edge 登录页 → 扫码 → 继续
   ▼
获取官方字幕（ai-zh）
   │
   ├── 有字幕 ──► 下载字幕 JSON
   │
   └── 无字幕 ──► 下载 DASH 音频 → faster-whisper 本地转写
   │
   ▼
保存产物：D:\bilibili解析\<标题>_字幕.txt + <标题>_元信息.json
   │
   ▼
页面展示带时间戳全文，可复制 / 下载
```

## 二、运行

```powershell
cd D:\bili-parser
python server.py
# 浏览器打开 http://127.0.0.1:8765
```

依赖：

- 必需：Python 3.8+、`websocket-client`（读取登录态）
- 可选：`faster-whisper`（仅在无官方字幕、需要本地转写时使用，首次会下载模型）

### 配置在线大模型（生成总结）

在项目根目录新建 `config.json`（已加入 .gitignore，不会提交）：

```json
{
  "base": "https://api.deepseek.com",
  "key": "sk-你的key",
  "model": "deepseek-chat"
}
```

`base` 使用 OpenAI 兼容地址，可替换为其他服务商；也可用环境变量 `BILI_LLM_BASE` / `BILI_LLM_KEY` / `BILI_LLM_MODEL` 覆盖。

## 三、目录结构

```
bili-parser/
├── server.py          # 本地 HTTP 服务与 API
├── core/
│   ├── bili.py        # B 站接口：链接解析 / wbi 签名 / 字幕 / 音频流
│   ├── browser.py     # Edge 登录态管理（profile 复用 + CDP 读 Cookie）
│   ├── asr.py         # 本地语音识别兜底
│   └── pipeline.py    # 解析流水线与任务状态
├── static/            # 前端页面
├── cache/             # 临时音频与模型（不入库，可删）
└── README.md
```

## 四、登录态机制

- 使用固定配置目录 `D:\bilibili解析\.bili_profile`，长期保留，扫码一次后续免登。
- Edge 以 `--remote-debugging-port` 启动，通过 CDP `Storage.getCookies` 读取**明文** Cookie。
- 为什么不用浏览器 Cookie 数据库：Edge / Chrome 已启用 **v20 应用绑定加密**，复制配置或离线解密都会失败；只有浏览器自身进程能解密。

## 五、输出约定

- 字幕：`D:\bilibili解析\<视频标题>_字幕.txt`，每行 `[mm:ss] 文本`
- 元信息：`D:\bilibili解析\<视频标题>_元信息.json`（视频信息、字幕来源、段数、字数）
- 登录配置：`D:\bilibili解析\.bili_profile`（长期保留）

## 六、缓存清理

- 音频文件在转写完成后自动删除
- `cache/models` 为语音识别模型，仅在触发过本地转写时存在，可手动删除
- 其余临时文件在 `cache/` 下，可整体删除

## 七、已知限制

- 仅解析第一个分 P
- 同一时间只允许一个解析任务
- 只支持 B 站（后续可扩展抖音 / YouTube）
- 暂未接入大模型自动摘要，提炼部分由对话中的 AI 完成

## 八、总结输出规范
提炼采用四段式，前三段只做转述、不掺杂主观感受：

1. 第三人称转述（约 200 字，主语为 UP 主）
2. 重点与执行步骤（一一对应，每条步骤附 UP 主给出的理由）
3. 反面对照中值得学习的句子（UP 主原话）
4. 值得思考的点（按视频长度，最多 10 条）

## 九、路线图

1. LLM 结构化提炼：章节划分、金句、行动项，支持按用户背景定制建议
2. 导出 Markdown / Obsidian 笔记
3. 批量解析收藏夹与 UP 主主页
4. 多平台支持
