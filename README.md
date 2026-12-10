# Vessel Meeting Automation — MVP

1. Create a Supabase project; run `schema.sql` in SQL Editor.
2. Copy `.streamlit/secrets.example.toml` to `.streamlit/secrets.toml`; fill app password and Supabase server credentials. Never commit this file.
3. Install Python 3.11+ and run `python -m pip install -r requirements.txt` then `python -m streamlit run app.py`.
4. In Settings, add each shipping line code exactly as printed in PPSA (e.g. CMA, COS), name, To and optional CC. Upload PDF, extract, save, review each vessel and fill Closing. QC is optional. Select emails and dry-run before live sending.
5. For live Outlook sending, ask IT to confirm Exchange Online, register an Entra application and approve application Mail.Send with access restricted to the designated sender mailbox (Exchange application RBAC or equivalent approved configuration). Fill Graph credentials. This implementation uses app-only authentication, not personal Outlook login. If on-premises Outlook is used, the sender module needs a different integration.

## Limitations / operational safeguards
- Tested parser against the supplied PPSA only; scanned or differently structured PDFs need additional extraction logic. Review all rows. Original PDF bytes are not stored, only filename/hash and extracted records.
- Shared password is a development gate, not production identity management. Deploy behind corporate SSO/access controls and HTTPS; use least-privilege server credentials. Do not expose publicly.
- Closing is required free text, direction defaults from PDF when recognized, QC optional. Subject and date format are proposed defaults. Times are interpreted as local schedule times without timezone conversion.
- Graph 202 means accepted, not delivered. Duplicate content is blocked by a unique database key. Pending, unknown and rejected attempts require administrator reconciliation before retry; do not delete logs without checking Sent Items. Revised content can be sent again after review. Dry runs do not send or create delivery logs.
- History queries use default Supabase response limits; pagination and per-user auditing are future production work. No live Graph or Supabase integration test performed.
