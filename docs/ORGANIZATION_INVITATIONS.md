# Organization Invitations & Acceptance Auditing

This document details the architecture, security model, lifecycle, and API endpoints for organization invitations in the Atelier platform.

---

## 1. Overview & Security Architecture

Organization invitations enable administrators and owners to invite colleagues to join an organization with a designated role (`member`, `admin`, or `owner`).

Key design guarantees:
1. **Cryptographically Signed & Single-Use**:
   - Invitation links contain a cryptographically signed token generated via Django's signing infrastructure (`django.core.signing` with a distinct salt).
   - The token embeds the invitation ID, token secret, organization ID, and recipient email.
   - Once accepted, declined, or cancelled, the database record transitions out of `pending`, preventing any replay attacks.
2. **Time-Based Expiration**:
   - Each invitation defines an `expires_at` timestamp based on `ORGANIZATION_INVITATION_EXPIRY_DAYS` (default: 7 days).
   - Expired invitations cannot be accepted or verified.
3. **Role Permission & Hierarchy Enforcement**:
   - **Organization Owners**: Can invite users as `owner`, `admin`, or `member`; can resend and cancel any invitation.
   - **Organization Admins**: Can invite users as `admin` or `member`. Attempting to invite an `owner` is rejected with `403 Forbidden`. Admins cannot resend or cancel owner invitations.
   - **Organization Members**: Cannot view, create, or modify invitations (`403 Forbidden`).
4. **Email Identity Verification**:
   - When accepting an invitation, the signed-in user's email must match the invited email address (case-insensitive). Attempting to accept from a different user account returns `403 Forbidden`.
   - If the user is already a member of the organization, the request returns `400 Bad Request`.
5. **Comprehensive Acceptance Auditing**:
   - Every lifecycle event records an immutable `OrganizationAuditLog` entry.
   - In addition, all actions write structured global administrative audit events via `record_admin_event()` into the `AuditEvent` ledger.

---

## 2. Invitation Lifecycle State Machine

```
                      ┌──────────────────────┐
                      │      Created         │
                      │  (status: pending)   │
                      └──────────┬───────────┘
                                 │
            ┌────────────────────┼────────────────────┐
            │ (expires_at reached│                    │
            ▼                    ▼                    ▼
     ┌─────────────┐     ┌──────────────┐     ┌──────────────┐
     │   Expired   │     │   Cancelled  │     │   Declined   │
     └──────┬──────┘     └──────────────┘     └──────────────┘
            │ (resend)                        
            ▼                                 
     ┌─────────────┐                          ┌──────────────┐
     │   Pending   ├─────────────────────────►│   Accepted   │
     │ (new token) │     (user accepts)       │ (membership) │
     └─────────────┘                          └──────────────┘
```

- **Resend**: Generates a new cryptographic secret and refreshes `expires_at` to `now + expiry_days`, invalidating previous links.
- **Cancel**: Permanently transitions pending invitation to `cancelled`.
- **Accept**: Atomically adds the user to `OrganizationMembership` with the specified role, marks the invitation as `accepted`, records `accepted_at` and `accepted_by`, and invalidates cached organization role permissions.

---

## 3. Email Notification

Upon creation or resend, an email is dispatched to the invited address with a single-use URL:

```
Subject: You have been invited to join <Organization Name> on Atelier
Body:
Hello,

<Inviter> has invited you to join <Organization Name> as a <Role>.

To accept this invitation and join the organization, please click the link below:
https://atelier.dev/invitations/accept?token=<signed_token>

This invitation is single-use and will expire on <UTC Date>.
```

---

## 4. API Reference

### 4.1 Organization Scoped Endpoints (Owners & Admins)

#### List Invitations
```http
GET /api/organizations/{org_id}/invitations/?status=pending
Authorization: Bearer <token>
```
Returns a paginated list of invitations for the organization.

#### Create Invitation
```http
POST /api/organizations/{org_id}/invitations/
Authorization: Bearer <token>
Content-Type: application/json

{
  "email": "engineer@example.com",
  "role": "member"
}
```
*Permissions*: `admin` (for member/admin roles) or `owner` (for any role).
*Returns*: HTTP 201 Created with full invitation details including `signed_token`.

#### Retrieve Invitation Detail
```http
GET /api/organizations/{org_id}/invitations/{id}/
Authorization: Bearer <token>
```

#### Resend Invitation
```http
POST /api/organizations/{org_id}/invitations/{id}/resend/
Authorization: Bearer <token>
```
Refreshes the token and expiration date, sends a new email notification, and records audit events.

#### Cancel Invitation
```http
POST /api/organizations/{org_id}/invitations/{id}/cancel/
Authorization: Bearer <token>
```
Cancels an active pending invitation.

#### Delete Invitation
```http
DELETE /api/organizations/{org_id}/invitations/{id}/
Authorization: Bearer <token>
```

---

### 4.2 Recipient & Acceptance Endpoints

#### Verify Invitation Token
```http
GET /api/organizations/invitations/verify/?token={signed_token}
```
*Access*: Public / Anonymous.
*Response*:
```json
{
  "invitation_id": 42,
  "organization_id": 7,
  "organization_name": "Acme Corp",
  "email": "engineer@example.com",
  "role": "member",
  "invited_by_username": "org_admin",
  "expires_at": "2026-12-06T12:00:00Z",
  "status": "pending"
}
```

#### Accept Invitation
```http
POST /api/organizations/invitations/accept/
Authorization: Bearer <token>
Content-Type: application/json

{
  "token": "{signed_token}"
}
```
*Access*: Authenticated user whose email matches the invitation.
*Response*: HTTP 200 OK
```json
{
  "detail": "Invitation accepted successfully.",
  "organization_id": 7,
  "organization_name": "Acme Corp",
  "role": "member",
  "membership_id": 18
}
```

#### Decline Invitation
```http
POST /api/organizations/invitations/decline/
Content-Type: application/json

{
  "token": "{signed_token}"
}
```
*Response*: HTTP 200 OK `{"detail": "Invitation declined."}`.

---

## 5. Audit Events

| Event Operation | Trigger | Target Model | Changes Payload |
| --- | --- | --- | --- |
| `invitation_created` | Admin creates invitation | `OrganizationInvitation` | `email`, `role`, `expires_at`, `invitation_id` |
| `invitation_resent` | Admin resends invitation | `OrganizationInvitation` | `email`, `expires_at`, `invitation_id` |
| `invitation_cancelled` | Admin cancels invitation | `OrganizationInvitation` | `email`, `role`, `invitation_id` |
| `invitation_accepted` | Recipient accepts invitation | `OrganizationInvitation` | `email`, `role`, `user_id`, `invitation_id` |
| `invitation_declined` | Recipient declines invitation | `OrganizationInvitation` | `email`, `invitation_id` |
