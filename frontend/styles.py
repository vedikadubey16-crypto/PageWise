"""Minimal educational SaaS CSS styles and formatting helpers for PageWise."""

import html
import streamlit as st

SAAS_CSS = """
<style>
    .stApp {
        background-color: #F8FAFC;
        color: #0F172A;
    }
    section[data-testid="stSidebar"] {
        background-color: #FFFFFF;
        border-right: 1px solid #E2E8F0;
    }
    .pw-brand {
        display: flex;
        align-items: center;
        gap: 10px;
        padding: 4px 0 14px 0;
        border-bottom: 1px solid #E2E8F0;
        margin-bottom: 14px;
    }
    .pw-logo-mark {
        width: 34px;
        height: 34px;
        border-radius: 8px;
        background-color: #4F46E5;
        color: #FFFFFF;
        display: inline-flex;
        align-items: center;
        justify-content: center;
        font-weight: 700;
        font-size: 16px;
        letter-spacing: -0.02em;
    }
    .pw-brand-title {
        font-size: 1.15rem;
        font-weight: 700;
        color: #0F172A;
        line-height: 1.2;
    }
    .pw-brand-sub {
        font-size: 0.75rem;
        color: #64748B;
    }
    .pw-card {
        background-color: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 10px;
        padding: 18px 20px;
        margin-bottom: 14px;
    }
    .pw-card-title {
        font-size: 1.02rem;
        font-weight: 600;
        color: #0F172A;
        margin-bottom: 4px;
    }
    .pw-card-muted {
        font-size: 0.88rem;
        color: #475569;
        line-height: 1.5;
    }
    .pw-pill {
        display: inline-block;
        padding: 2px 10px;
        border-radius: 999px;
        font-size: 0.75rem;
        font-weight: 600;
    }
    .pw-pill-indexed {
        background-color: #ECFDF5;
        color: #047857;
        border: 1px solid #A7F3D0;
    }
    .pw-pill-processing {
        background-color: #EFF6FF;
        color: #1D4ED8;
        border: 1px solid #BFDBFE;
    }
    .pw-pill-failed {
        background-color: #FEF2F2;
        color: #B91C1C;
        border: 1px solid #FECACA;
    }
    .pw-topic-chip {
        display: inline-block;
        background-color: #EEF2FF;
        color: #3730A3;
        border: 1px solid #C7D2FE;
        border-radius: 999px;
        padding: 4px 12px;
        font-size: 0.82rem;
        font-weight: 500;
        margin: 0 6px 6px 0;
    }
    .pw-page-badge {
        display: inline-block;
        background-color: #F1F5F9;
        color: #334155;
        border: 1px solid #CBD5E1;
        border-radius: 6px;
        padding: 1px 8px;
        font-size: 0.75rem;
        font-weight: 600;
    }
    .pw-header-title {
        font-size: 1.65rem;
        font-weight: 700;
        color: #0F172A;
        margin-bottom: 2px;
    }
    .pw-header-sub {
        font-size: 0.95rem;
        color: #64748B;
        margin-bottom: 18px;
    }
</style>
"""


def inject_styles() -> None:
    """Inject clean SaaS styling into the Streamlit app."""
    st.markdown(SAAS_CSS, unsafe_allow_html=True)


def status_pill_html(status_value: str) -> str:
    """Return HTML badge for a document processing status."""
    safe = html.escape(status_value.upper())
    if status_value == "indexed":
        cls = "pw-pill pw-pill-indexed"
        label = "Ready"
    elif status_value == "failed":
        cls = "pw-pill pw-pill-failed"
        label = "Failed"
    else:
        cls = "pw-pill pw-pill-processing"
        label = safe.title()
    return f'<span class="{cls}">{label}</span>'


def format_file_size(num_bytes: int) -> str:
    """Human-readable file size formatter."""
    if num_bytes < 1024:
        return f"{num_bytes} B"
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024:.1f} KB"
    return f"{num_bytes / (1024 * 1024):.2f} MB"
