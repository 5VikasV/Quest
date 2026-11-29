"""Streamlit entry point for Quest's synthetic support desk."""

from datetime import UTC, datetime
from html import escape

import logging
import os
from pathlib import Path
from uuid import UUID, uuid4

import streamlit as st
from qdrant_client import QdrantClient

from quest.demo_data import DEMO, SEEDS
from quest.radar import detect_incidents, preview_incident
from quest.storage import LocalEmbedder, QdrantStore
from quest.triage import AREAS, Policy, Report, Triage, TriageUnavailable

st.set_page_config(page_title="Quest | Ticket triage", page_icon="✦", layout="wide")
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


styles = (Path(__file__).parent / "quest" / "style.css").read_text()
st.html(f"<style>{styles}</style>")

try:
    with st.spinner('Opening your workspace…'):
        triage = boot()
except Exception as exc:
    logger.error('startup_failed error_type=%s', type(exc).__name__)
    st.error('Quest could not start. Check the data directory, model download, and configuration.')
    st.stop()

try:
    with triage.lock:
        tickets = triage.store.recent(limit=10000)
except Exception as exc:
    logger.error('history_failed error_type=%s', type(exc).__name__)
    st.error('Ticket history is unavailable. Refresh to try again.')
    st.stop()


def open_review_queue():
    st.session_state.navigation = "Ticket library"
    st.session_state.library_status = "Needs review"


review_count = sum(ticket.decision.status == "needs_review" for ticket in tickets)
open_count = sum(ticket.decision.status == "open" for ticket in tickets)
with st.sidebar:
    st.html('<div class="brand"><span class="brand-mark">✦</span><span>quest<span class="brand-period">.</span></span></div>')
    st.html('<div class="workspace-switch"><span class="workspace-avatar">Q</span><div><strong>Support workspace</strong><span>Personal · Local storage</span></div></div>')
    st.html('<div class="nav-heading">WORKSPACE</div>')
    page = st.radio(
        'Workspace', ['Triage desk', 'Ticket library', 'How it works', 'Incident radar'],
        label_visibility='collapsed', key='navigation',
    )
    st.html(f'<div class="queue-heading">YOUR QUEUE</div><div class="sidebar-stats"><div><strong>{open_count}</strong><span>Open issues</span></div><div><strong>{review_count}</strong><span>Need review</span></div></div>')
    with st.container(key='review_shortcut'):
        st.html(f'<div class="review-copy"><span class="review-dot"></span><strong>{"Review queue is clear" if not review_count else "Ready for a closer look"}</strong><p>{"Every report has a decision." if not review_count else "Check uncertain matches and decide what happens next."}</p></div>')
        st.button(
            f'Review {review_count} report' + ('s' if review_count != 1 else ''),
            key='open_review_queue', on_click=open_review_queue,
            disabled=not review_count, width='stretch',
        )
    with st.container(key='sidebar_footer'):
        st.html('<div class="storage-card"><div><span class="connection-dot"></span><strong>Search index ready</strong></div><p>Reports saved on this computer.</p><span class="storage-mode">LOCAL WORKSPACE</span></div>')
        st.caption('Use synthetic reports in this demo.')


def badge(status):
    labels = {'open': 'Open', 'duplicate': 'Duplicate', 'needs_review': 'Needs review'}
    return f'<span class="status {status}">{labels[status]}</span>'


def show_candidates(candidates):
    if not candidates:
        st.caption('No matching open tickets in this product area.')
    for candidate in candidates:
        score = max(0.0, min(1.0, candidate.score))
        st.html(f'''<div class="candidate"><div class="candidate-top"><span class="ticket-ref">{escape(candidate.ticket_id)}</span><span class="score">{score:.0%} similarity</span></div><div class="candidate-title">{escape(candidate.subject)}</div><div class="score-track"><span style="width:{score * 100:.1f}%"></span></div></div>''')


def reopen(request_id):
    try:
        with triage.lock:
            triage.store.reopen_duplicate(request_id)
            if st.session_state.get('attempt') and st.session_state.attempt[1] == request_id:
                st.session_state.result = triage.store.get(request_id)
        st.rerun()
    except Exception as exc:
        logger.error('reopen_failed error_type=%s', type(exc).__name__)
        st.error('Quest could not confirm the change. Refresh and check ticket history.')


st.caption('WORKSPACE / ' + page.upper())
if page == 'Triage desk':
    st.title('Every report, in the right place.')
    st.write('Find the signal in your support queue. Check a report, connect related issues, and keep work moving.')
else:
    st.title(page)
    descriptions = {'Ticket library': 'Explore the reports behind your support queue.', 'How it works': 'A clear path from incoming report to saved decision.', 'Incident radar': 'Spot a growing issue behind repeated reports, with the evidence to investigate.'}
    st.write(descriptions[page])

if page != 'How it works':
    with st.container(key="queue_summary"):
        metrics = st.columns(4)
        for column, label, value in zip(metrics, ['Total reports', 'Open issues', 'Duplicates linked', 'Awaiting review'], [len(tickets), sum(t.decision.status == 'open' for t in tickets), sum(t.decision.status == 'duplicate' for t in tickets), sum(t.decision.status == 'needs_review' for t in tickets)]):
            with column:
                st.metric(label, value)
    if len(tickets) == 10000:
        st.caption('Showing the latest 10,000 reports.')

if page == 'Triage desk':
    intake, outcome = st.columns([1.05, 1], gap='large')
    with intake, st.container(border=True, key='intake_panel'):
        st.subheader('New support report')
        st.caption('Describe what happened and which part of the product is affected.')
        st.selectbox('Try a sample report', list(DEMO), index=None, key='example', on_change=load_example, placeholder='Choose a demo scenario…')
        with st.form('report'):
            subject = st.text_input('Subject', max_chars=120, key='subject', placeholder='e.g. Checkout fails after applying a discount')
            description = st.text_area('What happened?', max_chars=1500, key='description', height=160, placeholder='Include the symptoms, steps to reproduce, and any error message.')
            area = st.selectbox('Product area', AREAS, key='area')
            submit = st.form_submit_button('Triage ticket', type='primary', width='stretch')
        if submit:
            st.session_state.pop('result', None)
            try:
                report = Report(subject, description, area)
                attempted = st.session_state.get('attempt')
                request_id = attempted[1] if attempted and attempted[0] == report else uuid4()
                st.session_state.attempt = (report, request_id)
                with st.spinner('Comparing this report with open tickets…'):
                    st.session_state.result = triage.submit(request_id, report)
                st.rerun()
            except (ValueError, TriageUnavailable) as exc:
                st.error(str(exc))
    with outcome, st.container(border=True, key='outcome_panel'):
        st.subheader('Decision & evidence')
        result = st.session_state.get('result')
        if result is None:
            st.html('<div class="empty-state"><div class="empty-symbol">✦</div><h3>Ready for your next report</h3><p>Submit a ticket to see the decision, matching issues, and evidence together.</p></div>')
            st.caption('Reports are compared against open issues in the same product area.')
        else:
            decision = result.decision
            if decision.status == 'needs_review':
                st.warning(LABELS[decision.status])
            else:
                st.success(LABELS[decision.status])
            st.markdown('**' + result.report.subject.replace('*', '') + '**')
            st.write(decision.reason)
            st.caption('SAVED REPORT')
            st.html(f'<div class="ticket-id">{escape(result.ticket_id)}</div>')
            if decision.parent_ticket_id:
                st.caption('LINKED TO')
                st.html(f'<div class="ticket-id">{escape(decision.parent_ticket_id)}</div>')
            st.markdown('**Closest open issues**')
            show_candidates(result.candidates)
            if decision.status == 'duplicate':
                st.button('Reopen this duplicate as a separate issue', key='reopen_result', on_click=reopen, args=(st.session_state.attempt[1],), width='stretch')
    st.subheader('Recent activity')
    if not tickets:
        st.info('Your saved reports will appear here.')
    for ticket in tickets[:5]:
        st.html(f'<div class="activity"><div><span class="activity-title">{escape(ticket.report.subject)}</span><div class="activity-meta">{escape(ticket.report.product_area)} · {escape(ticket.ticket_id)} · {escape(ticket.created_at[:10])}</div></div>{badge(ticket.decision.status)}</div>')

elif page == 'Ticket library':
    search, product, status = st.columns([2, 1, 1])
    query = search.text_input('Search tickets', placeholder='Search subject, description, or ticket ID…')
    area_filter = product.selectbox('Product area', ['All products', *AREAS])
    status_filter = status.selectbox('Status', ['All statuses', 'Open', 'Duplicate', 'Needs review'], key='library_status')
    status_map = {'Open': 'open', 'Duplicate': 'duplicate', 'Needs review': 'needs_review'}
    filtered = [t for t in tickets if (not query or query.casefold() in (t.ticket_id + ' ' + t.report.text).casefold()) and (area_filter == 'All products' or t.report.product_area == area_filter) and (status_filter == 'All statuses' or t.decision.status == status_map[status_filter])]
    st.caption(f'{len(filtered)} reports found')
    if not filtered:
        st.info('No reports match these filters. Try another search or status.')
    for ticket in filtered[:50]:
        with st.expander(f'{ticket.report.subject} · {ticket.report.product_area} · {"Open" if ticket.decision.status == "open" else LABELS[ticket.decision.status]}'):
            st.html(badge(ticket.decision.status))
            st.caption(ticket.ticket_id + ' · ' + ticket.created_at[:19].replace('T', ' ') + ' UTC')
            st.write(ticket.report.description)
            st.markdown('**Decision**')
            st.write(ticket.decision.reason)
            if ticket.decision.parent_ticket_id:
                st.html(f'<div class="ticket-id">{escape(ticket.decision.parent_ticket_id)}</div>')
            show_candidates(ticket.candidates)
            if ticket.decision.status == 'duplicate':
                st.button('Reopen as a separate issue', key='reopen_' + ticket.ticket_id, on_click=reopen, args=(UUID(ticket.ticket_id.removeprefix('Q-')),))
    if len(filtered) > 50:
        st.caption('Showing the latest 50 matches. Narrow your search to find a specific report.')

elif page == 'Incident radar':
    now = datetime.now(UTC)
    preview = st.toggle('Preview a sample spike', key='radar_preview')
    if preview:
        st.info('Synthetic preview. These reports are not saved and do not affect your live queue.')
    signals = detect_incidents(preview_incident(now) if preview else tickets, now)
    st.caption('Flags at least 3 linked reports in 60 minutes, with at least twice the volume of the previous 60 minutes. Updates when this page refreshes.')
    st.button('Refresh signals', key='refresh_radar')
    if not signals:
        st.success('No growing report bursts detected.')
        st.write('Use the sample preview to explore a burst, or return after more related reports arrive.')
    for signal in signals:
        with st.container(border=True):
            st.warning('Potential incident · Investigate')
            st.subheader(signal.parent.report.subject)
            st.caption(signal.parent.report.product_area + ' · ' + signal.parent.ticket_id)
            current_window, last_window = st.columns(2)
            current_window.metric('Linked reports · last hour', len(signal.reports))
            last_window.metric('Linked reports · previous hour', signal.previous_count)
            st.write('A rising cluster of linked reports may indicate a wider problem. Confirm the symptoms and impact before escalating.')
            st.markdown('**Report timeline**')
            st.dataframe([
                {'Time (UTC)': datetime.fromisoformat(report.created_at).astimezone(UTC).strftime('%H:%M:%S'),
                 'Ticket': report.ticket_id, 'Subject': report.report.subject}
                for report in signal.reports
            ], hide_index=True, width='stretch')
            with st.expander('Inspect the supporting reports'):
                for report in signal.reports:
                    st.text(report.ticket_id + ' · ' + report.report.subject)
                    st.write(report.report.description)
            st.download_button('Download investigation brief', data=signal.brief(), file_name='quest-investigation.txt', mime='text/plain', key='brief_' + signal.parent.ticket_id)
    st.caption('Counts refer to reports, not unique customers. Reopening an incorrect duplicate removes that link from this signal. Baseline windows use UTC.')

else:
    for title, copy in [('Describe the issue', 'Add the symptoms and affected product. Specific details help distinguish similar reports.'), ('Find related open tickets', 'Semantic search compares the meaning of reports within the same product area.'), ('Make a decision', 'Strong matches are linked. Distinct issues become open tickets. Ambiguous reports go to review.'), ('Keep the evidence', 'Each saved report retains its decision and candidate matches. Reopen a duplicate if it needs its own investigation.')]:
        with st.container(border=True):
            st.subheader(title)
            st.write(copy)
    with st.expander('How dashboard decisions are made'):
        st.write('The dashboard uses local embeddings and configurable similarity thresholds. Similarity measures relatedness, rather than certainty that two issues have the same cause.')
        st.json({'review_threshold': triage.policy.review_score, 'duplicate_threshold': triage.policy.duplicate_score, 'required_lead': triage.policy.duplicate_margin})
        st.caption('The separate HiDevs assessment entry uses OpenAI to compare retrieved evidence.')
