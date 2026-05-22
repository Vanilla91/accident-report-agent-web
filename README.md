# 事故调查报告自动生成系统

基于 Word 模板 + DeepSeek API 自动生成事故调查报告的本地 Web 应用。

## 功能

- 上传 Word 模板（.docx），自动识别文档结构
- 智能检测标题（Word 标题样式 + 中文编号 "一、"、"（一）"、"1."、"1.1" 等）
- 识别占位符：`[xxxx]` = 待生成文本，`[ppppp]` = 待插入图片
- 调用 DeepSeek API 根据事故信息自动生成报告内容
- 保持原 Word 模板样式，生成最终 .docx 文件并下载

## 技术栈

| 组件 | 技术 |
|------|------|
| 后端 | FastAPI + Uvicorn |
| 前端 | Streamlit |
| 文档处理 | python-docx |
| AI 生成 | DeepSeek API (OpenAI 兼容) |
| Python | 3.13 |

## 快速开始

### 1. 克隆项目 / 进入目录

```bash
cd accident-report-agent
```

### 2. 创建虚拟环境并安装依赖

```bash
python -m venv .venv
.venv\Scripts\activate       # Windows
# source .venv/bin/activate  # macOS / Linux

pip install -r requirements.txt
```

### 3. 配置 DeepSeek API Key

```bash
copy .env.example .env       # Windows
# cp .env.example .env       # macOS / Linux
```

编辑 `.env` 文件，填入你的 DeepSeek API Key：

```
DEEPSEEK_API_KEY=sk-your-actual-api-key
```

> 获取 API Key: https://platform.deepseek.com/

### 4. 启动服务

```bash
python run.py
```

- FastAPI 后端: http://127.0.0.1:8000 （API 文档: http://127.0.0.1:8000/docs）
- Streamlit 前端: http://127.0.0.1:8501

也可分别启动：

```bash
python run.py --api-only   # 仅 FastAPI
python run.py --ui-only    # 仅 Streamlit
```

## 使用流程

### 1. 准备 Word 模板

创建 `.docx` 文件，在其中使用占位符：

- **文本占位符** `[xxxx]`：形如 `[事故原因]`、`[事故经过]`、`[调查结论]`。系统会自动识别并调用 DeepSeek 生成内容。
- **图片占位符** `[ppppp]`：标记需要插入图片的位置。

模板中可以使用 Word 自带的 Heading 1/2/3 样式，或中文编号标题：
- `一、` — 一级标题
- `（一）` — 二级标题
- `1.` / `(1)` — 编号标题
- `1.1` — 子编号标题

示例模板结构：

```
一、事故概况
    [事故时间]
    [事故地点]
    [ppppp]          ← 此处插入事故现场图片
二、事故经过
    [事故经过描述]
（一）直接原因
    [直接原因分析]
（二）间接原因
    [间接原因分析]
三、结论与建议
    [调查结论]
```

### 2. 上传模板

在 Streamlit 界面中上传你的 `.docx` 模板文件，系统会自动解析并展示：
- 检测到的标题层级
- 文本占位符列表
- 图片占位符列表

### 3. 填写事故信息

- **事故经过**：详细的事故调查报告文本
- **解体情况**：事故导致的解体/损坏情况简述
- **结论**：事故调查的初步结论
- **手动填写占位符**（可选）：展开 "手动填写特定占位符"，为某些占位符提供具体内容，其余由 AI 生成

### 4. 上传图片（如有图片占位符）

为每个 `[ppppp]` 占位符上传对应的图片文件（支持 PNG、JPG、BMP、GIF）。

### 5. 生成并下载

点击 "生成报告"，系统将：
1. 根据模板结构和事故信息调用 DeepSeek API 生成各章节内容
2. 替换文本占位符为生成的内容
3. 插入图片到对应位置
4. 保持原模板样式

生成完成后可直接下载 `.docx` 文件。

## 测试模板

项目 `templates/` 目录中可放置测试模板。以下为快速测试步骤：

1. 在 Word 中创建测试模板，包含若干 `[xxxx]` 和 `[ppppp]` 占位符
2. 使用不同标题样式（Heading 1/2/3 + 中文编号）测试标题识别
3. 上传模板，检查解析结果是否正确
4. 填写测试事故信息，生成报告
5. 检查生成的 .docx 文件样式是否与模板一致

## API 接口

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/health` | 健康检查 |
| POST | `/api/upload-template` | 上传并解析模板 |
| POST | `/api/generate` | 生成报告 |
| GET | `/api/download/{filename}` | 下载生成的报告 |

详见 http://127.0.0.1:8000/docs

## 项目结构

```
accident-report-agent/
├── app/
│   ├── __init__.py
│   ├── config.py          # 配置管理（.env 加载）
│   ├── models.py          # Pydantic 数据模型
│   ├── placeholder.py     # 占位符检测与分类
│   ├── heading_detect.py  # 标题检测（Word 样式 + 中文编号）
│   ├── docx_parser.py     # Word 模板解析
│   ├── docx_generator.py  # Word 报告生成
│   ├── llm_client.py      # DeepSeek API 客户端
│   ├── router.py          # FastAPI 路由
│   └── main.py            # FastAPI 应用入口
├── frontend/
│   ├── __init__.py
│   └── app.py             # Streamlit 前端界面
├── templates/             # Word 模板存放目录
├── uploads/               # 上传文件存放目录
├── outputs/               # 生成报告输出目录
├── tests/
├── .env.example           # 环境变量示例
├── .gitignore
├── requirements.txt       # Python 依赖
├── run.py                 # 一键启动脚本
└── README.md              # 本文档
```

## 公网临时访问

如需让其他人通过公网访问本机运行的系统，可以使用 Cloudflare Quick Tunnel。

1. 在本机安装 `cloudflared.exe`。
2. 启动系统和隧道：

```powershell
.\.venv\Scripts\python.exe run.py --tunnel
```

终端会输出一个临时的 `https://*.trycloudflare.com` 地址，把这个地址发给其他用户即可。使用期间请保持终端窗口不要关闭。

如果 `cloudflared.exe` 没有加入 `PATH`，可以指定完整路径：

```powershell
.\.venv\Scripts\python.exe run.py --tunnel --cloudflared "C:\path\to\cloudflared.exe"
```
