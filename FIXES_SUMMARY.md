# Production-Readiness Fixes (v1.1)

This document summarizes the fixes applied to address 5 critical production-readiness gaps identified in the telephony platform.

## 1. Manager Routing - Remove Hardcoded "101"

### Problem
All calls defaulted to manager extension "101" because of hardcoded defaults throughout the codebase. Bitrix manager assignments were ignored.

### Solution
**Removed all hardcoded defaults and made manager assignment explicit:**

- **`app/tasks/call_tasks.py`**
  - `dial_lead(lead_id, manager_extension)`: Removed default value; now requires explicit parameter
  - `scan_and_schedule_new_leads()`: Now **skips** leads without `assigned_manager_id` and logs warning
  - Both NEW lead scanning and overdue SCHEDULED callbacks now require manager assignment
  
- **`app/routers/leads.py`**
  - `POST /leads`: Warns if new lead created without `assigned_manager_id`
  - `PATCH /leads/{id}/status`: Warns if scheduling callback without manager assignment
  
- **`app/routers/webhooks.py`**
  - `ONCRMLEADCALLADD`: Now **requires** `MANAGER_ID` field; rejects calls without it
  - `ONCRMLEADADD`: Now captures `MANAGER_ID` and stores as `assigned_manager_id`
  - Both handlers update lead's `assigned_manager_id` when receiving manager data from Bitrix

### How to Use
**Assign managers to leads via:**
1. **Bitrix webhook**: Send `MANAGER_ID` in `ONCRMLEADCALLADD` or `ONCRMLEADADD` payloads
2. **API**: Call `PATCH /leads/{id}/status` with `assigned_manager_id` field
3. **Bitrix incoming leads**: Populate `MANAGER_ID` when creating leads in Bitrix

### Files Changed
- `app/tasks/call_tasks.py`: dial_lead(), scan_and_schedule_new_leads()
- `app/routers/leads.py`: create_lead(), update_lead_status()
- `app/routers/webhooks.py`: handle_bitrix_event_async()

---

## 2. Call Recording Path - Never Populated

### Problem
The `Call.recording_path` field was defined but never populated. Asterisk wrote recordings to disk but the app never captured the path, so recordings couldn't be attached to Bitrix.

### Solution
**New webhook endpoint to capture recording paths from Asterisk:**

- **New endpoint**: `POST /webhooks/recording`
  - Accepts: `{asterisk_unique_id, recording_path}`
  - Stores path in `Call.recording_path`
  - Logs the path for audit trail

- **Asterisk dialplan updates** (`asterisk/extensions.conf`):
  - Added `notify-recording` Gosub helper (like `notify-result`)
  - `[autodialer]` context now POSTs recording path after MixMonitor
  - `[from-trunk]` (inbound) context now records and POSTs path
  - `[from-internal]` (manager softphone) still records but doesn't POST (no CALL_TOKEN)

- **Bitrix sync** (`app/tasks/sync_tasks.py`):
  - `sync_call_to_bitrix` now has a populated `recording_url` parameter
  - `BitrixSyncService.sync_call_finish()` now attaches recording via `telephony.externalcall.attachrecord`

### How to Use
1. Asterisk automatically posts recording paths after MixMonitor completes
2. `Call.recording_path` is populated automatically
3. `sync_call_to_bitrix` attaches to Bitrix on call completion

### Files Changed
- `asterisk/extensions.conf`: notify-recording helper, MixMonitor in [autodialer] and [from-trunk]
- `app/routers/webhooks.py`: New CallRecordingPayload class and process_recording_async()

---

## 3. WhatsApp Messages - Text-Only to HSM Templates

### Problem
WhatsApp integration only sent free-form text messages. Meta's API blocks text messages outside the 24-hour customer service window unless they're pre-approved HSM (template) messages. This would fail in production for day-3+ follow-ups.

### Solution
**Added HSM template support to WhatsApp client:**

- **`app/clients/whatsapp.py`**
  - New method: `send_template(to_phone, template_name, language_code, parameters)`
  - Implements Meta template API with parameter substitution
  - `send_message()` retained for testing but now logs warning
  
- **`app/services/notification_service.py`**
  - `send_lead_whatsapp()` now accepts `template_name` parameter
  - If `template_name` provided: uses `send_template()`
  - If not provided: falls back to text with warning log
  - Added `WHATSAPP_TEMPLATES` registry with template metadata

### How to Use
**Production flow:**
1. Create HSM template in Meta's WhatsApp Business Account
2. Approve template (requires Meta's review)
3. Pass `template_name` to `send_lead_whatsapp(template_name="lead_followup_ru")`
4. If parameters needed, update `send_lead_whatsapp()` signature to accept and pass them

**Testing flow:**
- Use `send_message()` within the 24-hour window (doesn't require approval)
- Or create a dummy approved template and use `send_template()`

### Files Changed
- `app/clients/whatsapp.py`: New send_template() method
- `app/services/notification_service.py`: Updated send_lead_whatsapp(), added WHATSAPP_TEMPLATES registry

---

## 4. Bitrix Integration - Enforce Manager Assignment

### Problem
Bitrix webhooks could send manager IDs, but the code defaulted to "101" if missing. This meant Bitrix manager assignments were effectively ignored.

### Solution
**Bitrix webhooks now enforce manager assignment:**

- **`ONCRMLEADCALLADD`** (call button):
  - Requires `MANAGER_ID` field; rejects call without it
  - Returns 200 with `"action": "ignored", "reason": "missing_manager_id"`
  - Updates lead's `assigned_manager_id` when received
  
- **`ONCRMLEADADD`** (new lead):
  - Captures `MANAGER_ID` if present
  - Stores as `assigned_manager_id` on local lead
  - Logs assignment for audit trail

### How to Use
**In Bitrix webhook payload:**
```json
{
  "event": "ONCRMLEADCALLADD",
  "data": {
    "FIELDS": {
      "LEAD_ID": "123",
      "PHONE": "77001234567",
      "MANAGER_ID": "103"
    }
  },
  "auth": { "application_token": "..." }
}
```

### Files Changed
- `app/routers/webhooks.py`: handle_bitrix_event_async() - enforce MANAGER_ID

---

## 5. Inbound Call Recording

### Problem
Inbound calls (from tracking numbers) were not recorded.

### Solution
**Added recording to inbound context:**

- **`asterisk/extensions.conf`**
  - `[from-trunk]` now uses MixMonitor (same as outbound)
  - Recording path is POSTed to `/webhooks/recording`
  - Inbound call quality and compliance improved

### Files Changed
- `asterisk/extensions.conf`: MixMonitor and notify-recording in [from-trunk]

---

## Testing Checklist

After deployment, verify:

### Manager Routing
- [ ] Create lead without `assigned_manager_id` → beat task should skip it (check logs)
- [ ] Assign manager via `PATCH /leads/{id}/status` → beat task should dial
- [ ] Send Bitrix webhook with `MANAGER_ID` → call should use that manager
- [ ] Send Bitrix webhook without `MANAGER_ID` → should log warning, skip call

### Call Recording
- [ ] Make outbound call → recording file created in `/var/spool/asterisk/monitor/`
- [ ] Check Call.recording_path in database → should be populated
- [ ] Sync to Bitrix → recording should appear in call history

### WhatsApp Templates
- [ ] Create an HSM template in Meta Business Account
- [ ] Update config with template name
- [ ] Send template via API → should succeed
- [ ] Try text fallback → should log warning but work (within 24h)

### Bitrix Integration
- [ ] Test ONCRMLEADCALLADD with MANAGER_ID → should dial with that manager
- [ ] Test ONCRMLEADCALLADD without MANAGER_ID → should reject
- [ ] Test ONCRMLEADADD with MANAGER_ID → should store assignment

---

## Remaining Backlog

### Inbound Call Queue Routing
Currently, inbound calls broadcast to all available managers via `Queue(managers)`. For skill-based or channel-based routing:
- Create additional queues in `asterisk/queues.conf` (e.g., `[premium]`, `[vip]`)
- Extend `[from-trunk]` dialplan to select queue based on `${EXTEN}` (tracking number)
- No app code changes needed — handled by Asterisk

### Two-Way Bitrix Sync
Currently one-way only (app → Bitrix). For two-way (Bitrix → app):
- Bitrix needs to send call result updates via ONCRMCALLUPDATE webhook
- App needs to handle inbound webhook: `POST /webhooks/bitrix-call-update`
- Map Bitrix call status → app CallResult enum
- Update Call record in database
- Not yet implemented; candidate for v1.2

---

## Deployment Notes

1. **Backward compatibility**: These changes break the existing API if callers relied on the `manager_extension="101"` default. All call dialing code must now provide explicit `manager_extension`.

2. **Database**: No schema changes required. The `Call.recording_path` field already exists.

3. **Asterisk**: Ensure `func_curl` module is loaded (required for webhooks).

4. **Bitrix**: Update webhook payloads to include `MANAGER_ID` field in both ONCRMLEADCALLADD and ONCRMLEADADD events.

5. **WhatsApp**: Create and approve HSM templates in Meta Business Account before using `send_template()`.

---

## Commit Hash
`0a4ea5e` - Fix production-readiness gaps: manager routing, call recording, WhatsApp templates
