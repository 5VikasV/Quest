# Quest — Ticket Triage Agent

> A proposed support agent that checks new tickets against existing open tickets in Qdrant, links duplicates, and files new issues automatically.

**Status:** Solution proposal. This README describes what we plan to build; it does not claim that an application is implemented yet.

## The problem

Support teams often receive several reports of the same issue, written in different ways. Manually checking for duplicates takes time, while filing every report as a separate issue splits context across tickets.

Quest would give each incoming report a clear outcome: link it to an existing issue, create a new ticket, or ask for review when the evidence is uncertain.

## What we can build

A small support dashboard with a ticket submission form and an agent activity panel. A user enters a subject, description, and product area. The agent searches Qdrant for related open tickets, evaluates the matches, and uses tools to persist its decision.

The result shows the ticket ID, the action taken, and a short explanation grounded in the matching ticket details.

### Example

An existing open ticket says:

> **TKT-104:** Checkout fails after applying a discount code.

A new report says:

> My payment page crashes whenever I use a promo code.

Quest retrieves TKT-104, checks whether the symptoms and product area match, and links the new report to it if the evidence is strong enough. If the report instead describes a different failure, Quest creates a new ticket. If the description is too vague, it asks for more information or sends the case for review.

## Agent workflow

```mermaid
flowchart TD
    A[Submit a support ticket] --> B[Validate and summarize the report]
    B --> C[Search open tickets in Qdrant]
    C --> D{Enough evidence to decide?}
    D -->|Clear duplicate| E[Link report to existing ticket]
    D -->|Distinct issue| F[Create a new ticket in Qdrant]
    D -->|Ambiguous| G[Ask for details or request review]
    E --> H[Return ticket ID and explanation]
    F --> H
    G --> H
```

1. **Read the report:** Extract the affected product, symptoms, and relevant error messages. Ask for missing information when the report cannot be meaningfully compared.
2. **Retrieve candidates:** Embed the subject and description, then search Qdrant using filters for open status and the relevant product or workspace.
3. **Assess duplicates:** Compare retrieved ticket details with the incoming report. Similar wording or a high similarity score alone should not trigger a duplicate link.
4. **Take action:** Call a tool to link the report or create a new ticket. Uncertain cases remain available for human review.
5. **Explain the outcome:** Return the stored ticket ID, the decision, and the evidence behind it. Report success only after the write succeeds.

## Core agent tools

These are proposed application tools that the agent can call; the backend implements their Qdrant reads and writes.

| Tool | Purpose |
| --- | --- |
| `search_open_tickets(query, filters)` | Retrieve the most relevant open tickets with their IDs, details, and similarity scores. |
| `get_ticket(ticket_id)` | Fetch the full record before deciding whether it matches. |
| `link_duplicate(report, parent_ticket_id, request_id)` | Store the incoming report with a reference to the existing parent ticket. |
| `create_ticket(report, request_id)` | Embed and save a new issue, returning its ticket ID. |

The agent chooses the appropriate tools. The backend validates tool arguments, enforces workspace boundaries, and prevents repeated submissions from creating duplicate records.

## Qdrant data design

For the MVP, use a `tickets` collection. Each point contains an embedding of the ticket subject and description plus a structured payload.

| Payload field | Purpose |
| --- | --- |
| `ticket_id` | Human-readable ticket reference. |
| `subject`, `description` | Original report text. |
| `status` | `open`, `closed`, `duplicate`, or `needs_review`. |
| `product_area` | Product or component used to narrow searches. |
| `workspace_id` | Boundary used to keep each workspace's tickets separate. |
| `parent_ticket_id` | Existing ticket reference for a duplicate; otherwise null. |
| `created_at` | Creation timestamp. |
| `request_id` | Stable submission reference used to make retries safe. |

Searches for duplicate candidates would filter to the current workspace and open tickets. Duplicate reports would remain stored for traceability without appearing as independent open issues. The embedding model and collection vector dimensions must agree.

## Proposed stack

| Layer | Choice |
| --- | --- |
| Interface | Streamlit for a quick demo with a submission form and ticket list. |
| Agent and backend | Python with an LLM that supports tool calling. |
| Semantic search and ticket storage | Qdrant with its Python client. |
| Embeddings | One consistent text embedding model for ingestion and search. |
| Demo data | A small, synthetic support dataset with known duplicate and distinct cases. |

Model credentials and Qdrant credentials would stay on the backend and be supplied through environment variables.

## MVP scope

- Submit a support ticket through a simple form.
- Search seeded open tickets in Qdrant.
- Show the retrieved candidates and the reason for the decision.
- Persist duplicate links or new tickets through agent tools.
- Handle unclear reports and failed writes explicitly.
- Display the saved result in a ticket list.

Email ingestion, external help-desk integrations, automatic resolution, and advanced analytics can follow after the core flow works.

## Suggested 45-minute build plan

| Time | Task |
| --- | --- |
| 0–10 minutes | Configure Qdrant, create the collection, and seed synthetic open tickets. |
| 10–25 minutes | Implement retrieval and write tools, then connect the agent's decision flow. |
| 25–35 minutes | Build the submission form, result panel, and ticket list. |
| 35–45 minutes | Run the demo cases and check the saved records. |

This is a prototype timebox assuming credentials and the development environment are ready.

## How we would demonstrate and validate it

| Scenario | Expected result |
| --- | --- |
| Same issue described with different words | Link to the correct open ticket and show its ID. |
| Similar subject but a different root problem | Create a separate ticket. |
| No relevant open ticket | Create a new ticket and retrieve it afterward. |
| Missing symptoms or ambiguous matches | Ask for details or mark for review. |
| Similar ticket exists only in another workspace | Exclude it from retrieval and linking. |
| Submit the same request twice | Return the original stored result without creating another record. |
| Qdrant write fails | Show the failure without claiming the ticket was saved. |

Similarity thresholds would be tuned on labeled examples rather than treated as universal constants. A small evaluation set would measure duplicate precision, missed duplicates, and successful persistence.

## Why this project is useful

Quest demonstrates an agent completing a concrete support workflow: retrieve relevant evidence, decide what to do, and write the outcome back to Qdrant. The demo makes each step visible and gives support staff a ticket reference they can act on.
