"""Streamlit entry point for Quest's synthetic support desk."""

import logging
import os
from pathlib import Path
from uuid import uuid4

import streamlit as st
from qdrant_client import QdrantClient

from quest.demo_data import DEMO, SEEDS
from quest.storage import LocalEmbedder, QdrantStore
from quest.triage import AREAS, Policy, Report, Triage, TriageUnavailable

st.set_page_config(page_title="Quest | Ticket triage", layout="wide")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger("quest.app")

LABELS = {"open": "New ticket", "duplicate": "Duplicate linked", "needs_review": "Needs review"}


@st.cache_resource
def boot() -> Triage:
    data = Path(os.getenv("QUEST_HOME", ".quest"))
    data.mkdir(parents=True, exist_ok=True)
    policy = Policy.from_env()
    embedder = LocalEmbedder(data / "models")
    client = QdrantClient(path=str(data / "qdrant"), force_disable_check_same_thread=True)
    try:
        store = QdrantStore(client, embedder)
        for ticket_id, report in SEEDS:
            store.seed(ticket_id, report)
    except Exception:
        client.close()
        raise
    return Triage(store, policy)


def load_example() -> None:
    example = DEMO.get(st.session_state.example)
    if example is None:
        return
    st.session_state.subject = example.subject
    st.session_state.description = example.description
    st.session_state.area = example.product_area


st.title("Quest")
st.caption("Support desk · Ticket triage")
st.write("Submit a support report to find related open tickets and save a triage decision.")
st.caption("Use synthetic tickets in this local demo.")

try:
    with st.spinner("Preparing the ticket index and local model…"):
        triage = boot()
except Exception as exc:
    logger.error("startup_failed error_type=%s", type(exc).__name__)
    st.error("Quest could not start. Check the data directory, model download, and configuration.")
    st.stop()

intake, outcome = st.columns([1, 1], gap="large")
with intake:
    st.subheader("New report")
    st.selectbox(
        "Fill a demo report",
        list(DEMO),
        index=None,
        key="example",
        on_change=load_example,
    )
    with st.form("report"):
        subject = st.text_input("Subject", max_chars=120, key="subject")
        description = st.text_area("Description", max_chars=1500, key="description")
        area = st.selectbox("Product area", AREAS, key="area")
        submit = st.form_submit_button("Triage ticket", type="primary")
    if submit:
        st.session_state.pop("result", None)
        try:
            report = Report(subject, description, area)
            attempted = st.session_state.get("attempt")
            request_id = attempted[1] if attempted and attempted[0] == report else uuid4()
            st.session_state.attempt = (report, request_id)
            with st.spinner("Checking open tickets…"):
                st.session_state.result = triage.submit(request_id, report)
        except (ValueError, TriageUnavailable) as exc:
            st.error(str(exc))

with outcome:
    st.subheader("Triage result")
    result = st.session_state.get("result")
    if result is None:
        st.info("Submit a report to see the decision and matching tickets.")
    else:
        decision = result.decision
        if decision.status == "needs_review":
            st.warning(LABELS[decision.status])
        else:
            st.success(LABELS[decision.status])
        st.text(f"Saved ticket: {result.ticket_id}")
        if decision.parent_ticket_id:
            st.text(f"Linked ticket: {decision.parent_ticket_id}")
        st.write(decision.reason)
        if result.candidates:
            st.dataframe([
                {"Ticket": item.ticket_id, "Subject": item.subject, "Similarity": round(item.score, 3)}
                for item in result.candidates
            ], hide_index=True, width="stretch")

st.subheader("Ticket history")
try:
    with triage.lock:
        tickets = triage.store.recent()
    st.dataframe([
        {
            "Ticket": ticket.ticket_id,
            "Subject": ticket.report.subject,
            "Product": ticket.report.product_area,
            "Status": "Open" if ticket.decision.status == "open" else LABELS[ticket.decision.status],
            "Linked ticket": ticket.decision.parent_ticket_id,
        }
        for ticket in tickets
    ], hide_index=True, width="stretch")
except Exception as exc:
    logger.error("history_failed error_type=%s", type(exc).__name__)
    st.error("Ticket history is temporarily unavailable.")

if result is not None and result.decision.status == "duplicate":
    if st.button("Reopen this duplicate as a separate issue"):
        try:
            with triage.lock:
                triage.store.reopen_duplicate(st.session_state.attempt[1])
                st.session_state.result = triage.store.get(st.session_state.attempt[1])
            st.rerun()
        except Exception as exc:
            logger.error("reopen_failed error_type=%s", type(exc).__name__)
            st.error("Quest could not confirm the change. Refresh and check ticket history.")
