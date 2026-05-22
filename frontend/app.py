"""Streamlit frontend for the Accident Report Generator.

Communicates with the FastAPI backend via HTTP.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import sys
import time
import uuid
from pathlib import Path

import streamlit as st
import httpx
import altair as alt
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) in sys.path:
    sys.path.remove(str(BASE_DIR))
sys.path.insert(0, str(BASE_DIR))

loaded_app_module = sys.modules.get("app")
if loaded_app_module is not None and not hasattr(loaded_app_module, "__path__"):
    sys.modules.pop("app", None)

from app.auth_store import (
    authenticate,
    create_user,
    list_reports,
    list_users,
    set_user_active,
    update_user_role,
)
from app.report_analysis import ANALYSIS_FIELDS, IMAGE_TOPICS
from frontend.helpers import unique_placeholders

API_BASE = "http://127.0.0.1:8000"


def fetch_shared_templates() -> list[dict]:
    try:
        resp = httpx.get(f"{API_BASE}/api/templates", timeout=10)
        if resp.status_code == 200:
            return resp.json().get("templates", [])
    except Exception:
        return []
    return []


def fetch_accident_records(role: str) -> list[dict]:
    try:
        resp = httpx.get(f"{API_BASE}/api/accident-records", params={"role": role}, timeout=15)
        if resp.status_code == 200:
            return resp.json().get("records", [])
    except Exception:
        return []
    return []


def parse_selected_template(filename: str) -> None:
    with st.spinner("正在解析共享模板..."):
        try:
            resp = httpx.get(f"{API_BASE}/api/templates/{filename}/parse", timeout=30)
            if resp.status_code == 200:
                result = resp.json()
                st.session_state["template_filename"] = result["filename"]
                st.session_state["structure"] = result["structure"]
                st.session_state["selected_shared_template"] = result["filename"]
                st.success(result.get("message", "模板解析成功"))
            else:
                st.error(f"模板解析失败: {resp.text}")
        except Exception as e:
            st.error(f"无法连接后端: {e}")


def render_shared_template_admin(role: str, username: str) -> None:
    if role not in {"super_admin", "admin"}:
        return

    with st.expander("共享模板管理", expanded=False):
        st.caption("管理员上传的模板会进入公共模板库，所有用户都可以在下拉菜单中选择。")
        shared_upload = st.file_uploader(
            "上传共享模板",
            type=["docx"],
            key="shared_template_upload",
            help="同名模板会被覆盖，用户下拉菜单显示模板文件名。",
        )
        if shared_upload and st.button("保存为共享模板", type="primary"):
            with st.spinner("正在保存共享模板..."):
                try:
                    files = {"file": (shared_upload.name, shared_upload.getvalue())}
                    data = {"uploaded_by": username, "role": role}
                    resp = httpx.post(f"{API_BASE}/api/templates", data=data, files=files, timeout=30)
                    if resp.status_code == 200:
                        result = resp.json()
                        st.success(result.get("message", "共享模板已保存"))
                        st.session_state["template_filename"] = result["filename"]
                        st.session_state["structure"] = result["structure"]
                        st.session_state["selected_shared_template"] = result["filename"]
                        st.rerun()
                    else:
                        st.error(f"共享模板保存失败: {resp.text}")
                except Exception as e:
                    st.error(f"无法连接后端: {e}")

        if role == "super_admin":
            templates = fetch_shared_templates()
            if templates:
                st.markdown("---")
                delete_name = st.selectbox(
                    "删除共享模板",
                    [item["filename"] for item in templates],
                    key="delete_shared_template_select",
                )
                if st.button("删除所选模板"):
                    try:
                        resp = httpx.delete(f"{API_BASE}/api/templates/{delete_name}", params={"role": role}, timeout=10)
                        if resp.status_code == 200:
                            if st.session_state.get("template_filename") == delete_name:
                                st.session_state.pop("template_filename", None)
                                st.session_state.pop("structure", None)
                                st.session_state.pop("selected_shared_template", None)
                            st.success(resp.json().get("message", "共享模板已删除"))
                            st.rerun()
                        else:
                            st.error(f"删除失败: {resp.text}")
                    except Exception as e:
                        st.error(f"无法连接后端: {e}")
            else:
                st.info("暂无可删除的共享模板")


def render_import_analysis_report() -> None:
    with st.expander("直接导入故障分析报告", expanded=False):
        st.caption("导入后会提取故障线路、投运时间、所属线路故障次数、电缆运行环境、故障概况、故障发生过程和报告图片，并预填到本次生成流程。")
        analysis_file = st.file_uploader(
            "选择故障分析报告 .docx",
            type=["docx"],
            key="analysis_report_upload",
        )
        if analysis_file and st.button("导入并预填", type="primary"):
            with st.spinner("正在导入故障分析报告..."):
                try:
                    files = {"file": (analysis_file.name, analysis_file.getvalue())}
                    resp = httpx.post(f"{API_BASE}/api/import-analysis-report", files=files, timeout=60)
                    if resp.status_code != 200:
                        st.error(f"导入失败: {resp.text}")
                        return
                    result = resp.json()
                    st.session_state["imported_analysis"] = result
                    fields = result.get("fields", {})
                    metadata = result.get("metadata", {})
                    overview = fields.get("故障概况", "")
                    process = fields.get("故障发生过程", "")
                    st.session_state["desc"] = "\n\n".join(part for part in (overview, process) if part)
                    if metadata.get("电缆故障原因"):
                        st.session_state["conclusion"] = metadata["电缆故障原因"]
                    st.success(result.get("message", "导入完成"))
                except Exception as e:
                    st.error(f"无法连接后端: {e}")

        imported = st.session_state.get("imported_analysis")
        if imported:
            st.markdown("**已提取字段**")
            metadata = imported.get("metadata", {})
            fields = imported.get("fields", {})
            preview = {**metadata, **fields}
            st.dataframe(
                [{"字段": key, "内容": value} for key, value in preview.items() if value],
                use_container_width=True,
                hide_index=True,
            )
            images = imported.get("images", [])
            if images:
                st.markdown("**已提取图片**")
                st.dataframe(
                    [{"图片文件": item["filename"], "识别用途": item.get("topic", "")} for item in images],
                    use_container_width=True,
                    hide_index=True,
                )


def render_accident_analysis_module(role: str) -> None:
    st.subheader("事故数据分析")
    records = fetch_accident_records(role)
    if not records:
        st.info("暂无可分析的报告数据。生成新报告后会自动沉淀到这里。")
        return

    df = pd.DataFrame(records)
    visible_fields = [
        "报告标题",
        "解体时间",
        "故障线路",
        "故障时间",
        "投运时间",
        "所属线路故障次数",
        "电缆运行环境",
        "电缆故障原因",
        "生成账号",
        "生成时间",
        "文件名",
    ]
    selected_columns = st.multiselect(
        "勾选表格字段",
        visible_fields,
        default=[field for field in visible_fields if field in {"报告标题", *ANALYSIS_FIELDS, "生成时间"}],
    )
    if selected_columns:
        st.dataframe(df[selected_columns], use_container_width=True, hide_index=True)

    try:
        export_resp = httpx.get(f"{API_BASE}/api/accident-records/export", params={"role": role}, timeout=20)
        if export_resp.status_code == 200:
            st.download_button(
                "导出 Excel",
                data=export_resp.content,
                file_name="事故管理模块数据.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                type="primary",
            )
    except Exception:
        st.warning("Excel 导出接口暂时不可用")

    st.markdown("---")
    st.subheader("图表分析")
    chart_fields = st.multiselect(
        "勾选参与图表的字段",
        ANALYSIS_FIELDS,
        default=["故障线路", "电缆故障原因"],
    )
    filtered = df.copy()
    for field in chart_fields:
        values = sorted(str(v) for v in filtered[field].dropna().unique() if str(v).strip())
        chosen = st.multiselect(f"{field}筛选", values, default=values, key=f"filter_{field}")
        if chosen:
            filtered = filtered[filtered[field].astype(str).isin(chosen)]

    if filtered.empty:
        st.info("当前筛选条件下没有数据。")
        return

    dimensions = chart_fields or ["电缆故障原因"]
    x_field = st.selectbox("横轴/分类字段", dimensions, index=0)
    y_mode = st.selectbox("统计值", ["记录数量", "所属线路故障次数"])
    chart_types = st.multiselect(
        "图表类型",
        ["饼图", "柱形图", "折线图", "箱式图"],
        default=["柱形图"],
        help="可同时选择柱形图和折线图，在同一个图中叠加显示。",
    )

    chart_df = filtered.copy()
    chart_df["所属线路故障次数_数值"] = pd.to_numeric(chart_df["所属线路故障次数"], errors="coerce").fillna(0)
    if y_mode == "记录数量":
        agg = chart_df.groupby(x_field, dropna=False).size().reset_index(name="数值")
    else:
        agg = chart_df.groupby(x_field, dropna=False)["所属线路故障次数_数值"].sum().reset_index(name="数值")
    agg[x_field] = agg[x_field].astype(str).replace({"": "未填写"})

    if "饼图" in chart_types:
        pie = alt.Chart(agg).mark_arc(innerRadius=35).encode(
            theta=alt.Theta("数值:Q"),
            color=alt.Color(f"{x_field}:N"),
            tooltip=[x_field, "数值"],
        )
        st.altair_chart(pie, use_container_width=True)

    layered = []
    if "柱形图" in chart_types:
        layered.append(alt.Chart(agg).mark_bar(opacity=0.75).encode(
            x=alt.X(f"{x_field}:N", sort="-y"),
            y=alt.Y("数值:Q"),
            tooltip=[x_field, "数值"],
        ))
    if "折线图" in chart_types:
        layered.append(alt.Chart(agg).mark_line(point=True, color="#d97706").encode(
            x=alt.X(f"{x_field}:N", sort="-y"),
            y=alt.Y("数值:Q"),
            tooltip=[x_field, "数值"],
        ))
    if layered:
        st.altair_chart(alt.layer(*layered).resolve_scale(y="shared"), use_container_width=True)

    if "箱式图" in chart_types:
        box = alt.Chart(chart_df).mark_boxplot().encode(
            x=alt.X(f"{x_field}:N"),
            y=alt.Y("所属线路故障次数_数值:Q", title="所属线路故障次数"),
            tooltip=[x_field, "所属线路故障次数_数值"],
        )
        st.altair_chart(box, use_container_width=True)


def imported_value_for_label(label: str) -> str:
    imported = st.session_state.get("imported_analysis") or {}
    metadata = imported.get("metadata", {})
    fields = imported.get("fields", {})
    values = {**metadata, **fields}
    normalized_label = (label or "").strip()
    for key, value in values.items():
        if value and (key in normalized_label or normalized_label in key):
            return value
    return ""


def imported_images_for_placeholder(label: str) -> list[str]:
    imported = st.session_state.get("imported_analysis") or {}
    images = imported.get("images", [])
    normalized_label = (label or "").strip()
    filenames: list[str] = []
    for item in images:
        topic = item.get("topic", "")
        if topic and (topic in normalized_label or normalized_label in topic):
            filenames.append(item["filename"])
    return filenames


def imported_images_as_extra(used_filenames: set[str]) -> list[dict]:
    imported = st.session_state.get("imported_analysis") or {}
    result = []
    for item in imported.get("images", []):
        filename = item.get("filename", "")
        if not filename or filename in used_filenames:
            continue
        result.append({
            "filename": filename,
            "title": item.get("topic", "") or Path(filename).stem,
            "heading": "",
        })
    return result


def reset_report_state() -> None:
    preserved = {
        "auth_user": st.session_state.get("auth_user"),
        "auth_role": st.session_state.get("auth_role"),
    }
    for key in list(st.session_state.keys()):
        del st.session_state[key]
    for key, value in preserved.items():
        if value:
            st.session_state[key] = value


def logout() -> None:
    for key in list(st.session_state.keys()):
        del st.session_state[key]


def require_login() -> bool:
    if st.session_state.get("auth_user"):
        return True

    st.markdown(
        """
        <style>
        .login-title {
            text-align: center;
            margin-top: 3rem;
            margin-bottom: .25rem;
            font-size: 2rem;
            font-weight: 700;
        }
        .login-subtitle {
            text-align: center;
            color: #64748b;
            margin-bottom: 1.5rem;
        }
        </style>
        <div class="login-title">事故调查报告自动生成系统</div>
        <div class="login-subtitle">登录后生成、管理和归档事故调查报告</div>
        """,
        unsafe_allow_html=True,
    )
    _, login_col, _ = st.columns([1.25, 1, 1.25])
    with login_col:
        with st.container(border=True):
            st.subheader("登录")
            with st.form("login_form"):
                username = st.text_input("账号")
                password = st.text_input("密码", type="password")
                submitted = st.form_submit_button("登录", type="primary", use_container_width=True)
    if submitted:
        user = authenticate(username, password)
        if user:
            st.session_state["auth_user"] = user["username"]
            st.session_state["auth_role"] = user["role"]
            st.rerun()
        else:
            with login_col:
                st.error("账号或密码错误，或账号已停用")
    return False


def render_account_management(role: str) -> None:
    st.subheader("账号管理")
    allowed_roles = ["user"] if role == "admin" else ["user", "admin"]
    with st.form("create_user_form"):
        new_username = st.text_input("新账号")
        new_password = st.text_input("初始密码", type="password")
        new_role = st.selectbox("账号类型", allowed_roles, format_func=lambda r: "管理员" if r == "admin" else "普通账号")
        submitted = st.form_submit_button("新建账号")
    if submitted:
        ok, message = create_user(new_username, new_password, new_role, role)
        if ok:
            st.success(message)
        else:
            st.error(message)

    users = list_users()
    st.dataframe(
        [
            {
                "账号": user["username"],
                "角色": user["role"],
                "状态": "启用" if user["is_active"] else "停用",
                "创建时间": user["created_at"],
            }
            for user in users
        ],
        use_container_width=True,
        hide_index=True,
    )

    if role == "super_admin":
        st.caption("超管可调整管理员/普通账号权限与启停状态；超管账号自身不可修改。")
        editable_users = [u for u in users if u["username"] != "yifan_he"]
        if editable_users:
            selected = st.selectbox("选择账号", [u["username"] for u in editable_users], key="manage_user_select")
            selected_user = next(u for u in editable_users if u["username"] == selected)
            col_role, col_active = st.columns(2)
            with col_role:
                role_value = st.selectbox(
                    "权限",
                    ["user", "admin"],
                    index=0 if selected_user["role"] == "user" else 1,
                    format_func=lambda r: "管理员" if r == "admin" else "普通账号",
                    key="manage_role_select",
                )
                if st.button("更新权限"):
                    ok, message = update_user_role(selected, role_value)
                    st.success(message) if ok else st.error(message)
            with col_active:
                active_value = st.checkbox("启用账号", value=bool(selected_user["is_active"]), key="manage_active_checkbox")
                if st.button("更新状态"):
                    ok, message = set_user_active(selected, active_value)
                    st.success(message) if ok else st.error(message)


def render_super_admin_reports() -> None:
    st.subheader("已生成报告")
    reports = list_reports()
    st.dataframe(
        [
            {
                "文件名": report["filename"],
                "报告标题": report.get("report_title", ""),
                "生成账号": report["generated_by"],
                "模板文件": report["template_filename"],
                "生成时间": report["created_at"],
            }
            for report in reports
        ],
        use_container_width=True,
        hide_index=True,
    )

st.set_page_config(
    page_title="事故调查报告生成系统",
    page_icon="📋",
    layout="wide",
)

st.markdown(
    """
    <style>
    [data-testid="stToolbar"] [title*="Deploy"],
    [data-testid="stToolbar"] a[href*="deploy"],
    [data-testid="stDeployButton"] {
        display: none !important;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

if not require_login():
    st.stop()
    raise SystemExit

auth_user = st.session_state["auth_user"]
auth_role = st.session_state["auth_role"]

# ── Sidebar ──────────────────────────────────────────
st.sidebar.title("📋 配置")
st.sidebar.caption(f"当前账号：{auth_user}")
st.sidebar.caption(f"角色：{auth_role}")
if st.sidebar.button("退出登录"):
    logout()
    st.rerun()

page_options = ["生成报告"]
if auth_role in {"super_admin", "admin"}:
    page_options.append("账号管理")
    page_options.append("管理模块")
page = st.sidebar.radio("功能", page_options)

# API health check
try:
    resp = httpx.get(f"{API_BASE}/api/health", timeout=3)
    if resp.status_code == 200:
        data = resp.json()
        if data.get("api_configured"):
            st.sidebar.success("✅ DeepSeek API 已配置")
        else:
            st.sidebar.warning("⚠️ DeepSeek API Key 未设置，请配置 .env 文件")
    else:
        st.sidebar.error("❌ 后端服务异常")
except Exception:
    st.sidebar.error("❌ 无法连接到后端服务，请先启动 FastAPI: python -m uvicorn app.main:app")

st.sidebar.markdown("---")
st.sidebar.caption("FastAPI 文档: http://127.0.0.1:8000/docs")

if page == "账号管理":
    st.title("账号管理")
    render_account_management(auth_role)
    st.stop()

if page == "管理模块":
    st.title("管理模块")
    if auth_role == "super_admin":
        render_account_management(auth_role)
        st.markdown("---")
        render_super_admin_reports()
        st.markdown("---")
    render_accident_analysis_module(auth_role)
    st.stop()

# ── Main UI ──────────────────────────────────────────
st.title("📋 事故调查报告自动生成系统")
st.caption("上传 Word 模板 → 填写事故信息 → 自动生成报告")

render_import_analysis_report()

# Step 1: Upload Template
st.header("1️⃣ 上传 Word 模板")

render_shared_template_admin(auth_role, auth_user)

shared_templates = fetch_shared_templates()
shared_template_names = [item["filename"] for item in shared_templates]

if shared_template_names:
    current_shared = st.session_state.get("selected_shared_template")
    selected_index = shared_template_names.index(current_shared) + 1 if current_shared in shared_template_names else 0
    selected_template = st.selectbox(
        "选择共享模板",
        options=["不使用共享模板"] + shared_template_names,
        index=selected_index,
        key="shared_template_select",
        help="这里显示的是管理员上传的共享模板文件名。",
    )
    if selected_template != "不使用共享模板":
        if st.session_state.get("selected_shared_template") != selected_template:
            parse_selected_template(selected_template)
        else:
            st.info(f"当前使用共享模板：{selected_template}")
else:
    st.info("暂无共享模板，可上传本次使用的 Word 模板。")

st.markdown("**或上传本次使用的模板**")
template_file = st.file_uploader(
    "选择本次使用的 .docx 模板文件",
    type=["docx"],
    help="普通用户上传的模板只用于当前这次生成，不会进入共享模板库。",
)

if template_file:
    # Upload to backend for parsing
    with st.spinner("正在解析模板..."):
        try:
            files = {"file": (template_file.name, template_file.getvalue())}
            resp = httpx.post(f"{API_BASE}/api/upload-template", files=files, timeout=30)
            if resp.status_code == 200:
                result = resp.json()
                st.session_state["template_filename"] = result["filename"]
                st.session_state["structure"] = result["structure"]
                st.session_state.pop("selected_shared_template", None)
                st.success(result.get("message", "模板上传成功"))
            else:
                st.error(f"模板解析失败: {resp.text}")
        except Exception as e:
            st.error(f"无法连接后端: {e}")

# Step 2: Show parsed structure
if "structure" in st.session_state:
    structure = st.session_state["structure"]

    st.header("2️⃣ 模板结构")

    col1, col2 = st.columns(2)

    with col1:
        st.subheader("📑 检测到的标题")
        if structure["headings"]:
            for h in structure["headings"]:
                indent = "　" * (h["level"] - 1)
                st.text(f"{indent}H{h['level']}: {h['text']}")
        else:
            st.info("未检测到标题")

    with col2:
        st.subheader("🔲 检测到的占位符")
        text_placeholders = [p for p in structure["placeholders"] if p["type"] == "text"]
        image_placeholders = [p for p in structure["placeholders"] if p["type"] == "image"]
        unique_text_placeholders = unique_placeholders(text_placeholders)
        required_text_placeholders = [p for p in unique_text_placeholders if p.get("requires_user_input")]
        optional_text_placeholders = [p for p in unique_text_placeholders if not p.get("requires_user_input")]
        unique_image_placeholders = unique_placeholders(image_placeholders)
        heading_options = [h["text"] for h in structure["headings"]]

        if text_placeholders:
            st.caption(f"文本占位符 ({len(text_placeholders)} 个):")
            for p in text_placeholders:
                context = f" ← {p['heading_context']}" if p["heading_context"] else ""
                st.text(f"  [{p['key']}]{context}")

        if image_placeholders:
            st.caption(f"图片占位符 ({len(image_placeholders)} 个):")
            for p in image_placeholders:
                st.text(f"  🖼️ [{p['key']}]")

    # Step 3: Required user-only fields
    user_texts: dict[str, str] = {}
    missing_required_inputs: list[str] = []
    enabled_placeholders: set[str] = set(st.session_state.get("enabled_placeholders", []))

    if required_text_placeholders:
        st.header("3️⃣ 必填字段")
        with st.container(border=True):
            for i, p in enumerate(required_text_placeholders):
                label = p["label"] or p["key"]
                context_hint = f"（{p['heading_context']}）" if p["heading_context"] else ""
                enabled_placeholders.add(p["key"])
                default_value = imported_value_for_label(label)
                widget_key = f"required_text_{i}_{p['key']}"
                if default_value and widget_key not in st.session_state:
                    st.session_state[widget_key] = default_value
                val = st.text_input(
                    f"{label} {context_hint}",
                    key=widget_key,
                    placeholder="该字段必须手动填写",
                )
                if val.strip():
                    user_texts[p["key"]] = val.strip()
                else:
                    missing_required_inputs.append(label)
            if missing_required_inputs:
                st.warning("以下必填字段尚未填写：" + "、".join(missing_required_inputs))

    # Step 4: Input accident information
    st.header("4️⃣ 填写事故信息")

    accident_description = st.text_area(
        "事故经过（事故调查报告文本）",
        height=200,
        placeholder="请详细描述事故发生的时间、地点、经过...",
        key="desc",
    )

    col_a, col_b = st.columns(2)
    with col_a:
        accident_summary = st.text_area(
            "解体情况简述",
            height=120,
            placeholder="简述事故导致的解体情况...",
            key="summary",
        )
    with col_b:
        conclusion = st.text_area(
            "结论",
            height=120,
            placeholder="事故调查的初步结论...",
            key="conclusion",
        )

    # Step 4b: Override AI-generated text placeholders
    if optional_text_placeholders:
        with st.expander("✏️ 文本占位符", expanded=True):
            if len(unique_text_placeholders) < len(text_placeholders):
                st.caption("同名文本占位符只需填写一次，生成时会替换所有同名位置。")
            for i, p in enumerate(optional_text_placeholders):
                label = p["label"] or p["key"]
                context_hint = f"（{p['heading_context']}）" if p["heading_context"] else ""
                enabled = st.checkbox(
                    f"启用：{label} {context_hint}",
                    value=True,
                    key=f"enable_text_{i}_{p['key']}",
                )
                if enabled:
                    enabled_placeholders.add(p["key"])
                    default_value = imported_value_for_label(label)
                    widget_key = f"text_{i}_{p['key']}"
                    if default_value and widget_key not in st.session_state:
                        st.session_state[widget_key] = default_value
                    val = st.text_area(
                        f"{label} 内容",
                        key=widget_key,
                        placeholder=f"留空则由 AI 自动生成 [{p['key']}] 的内容",
                        height=90,
                    )
                    if val.strip():
                        user_texts[p["key"]] = val.strip()
                else:
                    enabled_placeholders.discard(p["key"])
    st.session_state["user_texts"] = user_texts
    st.session_state["missing_required_inputs"] = missing_required_inputs
    st.session_state["enabled_placeholders"] = sorted(enabled_placeholders)

    # Step 5: Upload images for image placeholders
    has_image_placeholders = len(unique_image_placeholders) > 0
    if has_image_placeholders:
        st.header("5️⃣ 上传图片")
        st.caption("为模板中的图片占位符上传对应图片")
        if len(unique_image_placeholders) < len(image_placeholders):
            st.caption("同名图片占位符只需上传一次，生成时会复用到所有同名位置。")

        uploaded_images = {}
        imported_image_mapping = []
        used_imported_filenames: set[str] = set()
        enabled_placeholders = set(st.session_state.get("enabled_placeholders", []))
        for i, p in enumerate(unique_image_placeholders):
            label = p["label"] or p["key"]
            imported_filenames = imported_images_for_placeholder(label)
            enabled = st.checkbox(
                f"启用：{label}",
                value=True,
                key=f"enable_img_{i}_{p['key']}",
            )
            if enabled:
                enabled_placeholders.add(p["key"])
                if imported_filenames:
                    imported_image_mapping.append({"key": p["key"], "filenames": imported_filenames})
                    used_imported_filenames.update(imported_filenames)
                    st.caption(f"已匹配导入图片：{', '.join(imported_filenames)}")
                img_files = st.file_uploader(
                    f"为 [{p['key']}] 上传图片",
                    type=["png", "jpg", "jpeg", "bmp", "gif"],
                    key=f"img_{i}",
                    accept_multiple_files=True,
                )
                if img_files:
                    uploaded_images[p["key"]] = img_files
            else:
                enabled_placeholders.discard(p["key"])
        st.session_state["uploaded_images"] = uploaded_images
        st.session_state["imported_image_mapping"] = imported_image_mapping
        st.session_state["used_imported_filenames"] = used_imported_filenames
        st.session_state["enabled_placeholders"] = sorted(enabled_placeholders)
    else:
        st.session_state["uploaded_images"] = {}
        st.session_state["imported_image_mapping"] = []
        st.session_state["used_imported_filenames"] = set()

    # Step 5b: Additional images inserted into selected chapters
    st.header("5️⃣ 额外图片")
    st.caption("可新增任意数量图片，图题和编号会由 AI 根据章节与图片提示自动生成。")
    if "extra_image_count" not in st.session_state:
        st.session_state["extra_image_count"] = 0
    if st.button("新增图片"):
        st.session_state["extra_image_count"] += 1

    extra_images = []
    for i in range(st.session_state["extra_image_count"]):
        with st.container(border=True):
            st.caption(f"额外图片 {i + 1}")
            col_img, col_meta = st.columns([1, 1])
            with col_img:
                img_file = st.file_uploader(
                    "上传图片",
                    type=["png", "jpg", "jpeg", "bmp", "gif"],
                    key=f"extra_img_{i}",
                )
            with col_meta:
                hint = st.text_input("图题提示（可选）", key=f"extra_hint_{i}", placeholder="例如：电缆外观、绝缘层破损")
                heading = st.selectbox(
                    "插入章节",
                    options=["文末"] + heading_options,
                    key=f"extra_heading_{i}",
                )
            if img_file:
                file_key = f"extra_{i}"
                extra_images.append({
                    "file_key": file_key,
                    "file": img_file,
                    "hint": hint.strip(),
                    "heading": "" if heading == "文末" else heading,
                })
    st.session_state["extra_images"] = extra_images
    st.session_state["imported_extra_images"] = imported_images_as_extra(
        set(st.session_state.get("used_imported_filenames", set()))
    )
    if st.session_state["imported_extra_images"]:
        with st.expander("导入报告中的额外图片", expanded=False):
            st.dataframe(st.session_state["imported_extra_images"], use_container_width=True, hide_index=True)

    # Step 6: Generate
    st.header("6️⃣ 生成报告")

    can_generate = any([
        accident_description.strip(),
        accident_summary.strip(),
        conclusion.strip(),
    ]) or st.session_state.get("user_texts") or st.session_state.get("uploaded_images") or st.session_state.get("extra_images")
    can_generate = can_generate and not st.session_state.get("missing_required_inputs")

    if not can_generate:
        if st.session_state.get("missing_required_inputs"):
            st.warning("请先填写所有 tx 必填占位符")
        else:
            st.warning("请至少填写一项事故信息，或手动填写占位符内容")

    if st.button("🚀 生成报告", type="primary", disabled=not can_generate):
        try:
            progress_id = uuid.uuid4().hex
            form_data = {
                "template_filename": st.session_state["template_filename"],
                "accident_description": accident_description,
                "accident_summary": accident_summary,
                "conclusion": conclusion,
                "placeholder_texts": json.dumps(st.session_state.get("user_texts", {}), ensure_ascii=False),
                "enabled_placeholders": json.dumps(st.session_state.get("enabled_placeholders", []), ensure_ascii=False),
                "progress_id": progress_id,
                "generated_by": auth_user,
            }

            img_files = []
            for key, images in st.session_state.get("uploaded_images", {}).items():
                for image_index, img in enumerate(images):
                    stem = Path(img.name).stem or "image"
                    suffix = img.name.split(".")[-1]
                    upload_name = f"{key}__{image_index}__{stem}.{suffix}"
                    img_files.append(("files", (upload_name, img.getvalue())))
            extra_image_meta = []
            for item in st.session_state.get("extra_images", []):
                img = item["file"]
                file_key = item["file_key"]
                img_files.append(("files", (f"{file_key}.{img.name.split('.')[-1]}", img.getvalue())))
                extra_image_meta.append({
                    "file_key": file_key,
                    "hint": item["hint"],
                    "heading": item["heading"],
                })
            form_data["extra_images"] = json.dumps(extra_image_meta, ensure_ascii=False)
            form_data["imported_images"] = json.dumps(st.session_state.get("imported_image_mapping", []), ensure_ascii=False)
            form_data["imported_extra_images"] = json.dumps(st.session_state.get("imported_extra_images", []), ensure_ascii=False)

            progress_bar = st.progress(0, text="准备生成报告")
            status_box = st.empty()

            def submit_generate():
                return httpx.post(
                    f"{API_BASE}/api/generate",
                    data=form_data,
                    files=img_files,
                    timeout=300,
                )

            with ThreadPoolExecutor(max_workers=1) as executor:
                future = executor.submit(submit_generate)
                while not future.done():
                    try:
                        progress_resp = httpx.get(f"{API_BASE}/api/progress/{progress_id}", timeout=3)
                        progress = progress_resp.json()
                        percent = int(progress.get("percent", 0))
                        message = progress.get("message", "正在生成报告")
                        current = progress.get("current", 0)
                        total = progress.get("total", 0)
                        suffix = f"（{current}/{total}）" if total else ""
                        progress_bar.progress(percent, text=f"{message}{suffix}")
                        status_box.info(f"{message}{suffix}")
                    except Exception:
                        progress_bar.progress(5, text="正在连接生成任务")
                    time.sleep(0.5)

                resp = future.result()

            if resp.status_code == 200:
                result = resp.json()
                if result.get("success"):
                    progress_bar.progress(100, text="报告生成完成")
                    status_box.success(result.get("message", "报告生成成功"))
                    st.session_state["output_filename"] = result["output_filename"]
                    st.session_state["download_url"] = result["download_url"]
                else:
                    status_box.error(result.get("message", "报告生成失败"))
            else:
                status_box.error(f"请求失败 ({resp.status_code}): {resp.text}")

        except Exception as e:
            st.error(f"生成报告时出错: {e}")

    # Step 7: Download
    if "output_filename" in st.session_state:
        st.header("7️⃣ 下载报告")
        output_name = st.session_state["output_filename"]

        # Read the file from backend and offer download
        try:
            dl_resp = httpx.get(f"{API_BASE}/api/download/{output_name}", timeout=10)
            if dl_resp.status_code == 200:
                st.download_button(
                    label=f"📥 下载 {output_name}",
                    data=dl_resp.content,
                    file_name=output_name,
                    mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    type="primary",
                )
                if st.button("新增下一个报告", type="secondary"):
                    reset_report_state()
                    st.rerun()
            else:
                st.error("文件不可用")
        except Exception as e:
            st.error(f"下载失败: {e}")

st.markdown("---")
st.caption("事故调查报告自动生成系统 v1.0 | 使用 DeepSeek API 驱动")
