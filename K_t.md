# Resmed SMART on FHIR - Knowledge Transfer Document

## Executive Summary

**Project:** Resmed OSA Screener - Enterprise SMART on FHIR Integration  
**Tech Stack:** Java 21 + Spring Boot 3.4.3 (Backend) | React 18 + TypeScript (Frontend)  
**Integration:** EPIC EHR System  
**Purpose:** Pull patient data from EPIC, analyze OSA risk using AI, notify practitioners via CDS Hooks, launch SMART apps for additional insights

---

## 1. System Architecture Overview

```mermaid
graph LR
    EPIC[EPIC EHR] -->|CDS Hook| CDS[CDS Service]
    CDS -->|Card + Link| EPIC
    
    EPIC -->|OAuth Flow| SMART[SMART Launch]
    SMART -->|Session| REACT[React App]
    REACT -->|FHIR Proxy| SMART
    SMART -->|FHIR API| EPIC
    
    BULK[Bulk Export] -->|Scheduled| EPIC
    BULK -->|Store| DB[(Database)]
    DB -->|Analyze| AI[AI Service]
    AI -->|Recommendations| DB
    CDS -->|Query| DB
    
    style CDS fill:#e1f5ff
    style SMART fill:#fff4e1
    style BULK fill:#f0e1ff
    style REACT fill:#e1ffe1
```

---

## 2. Backend Architecture

### Technology Stack
- **Framework:** Spring Boot 3.4.3 with Java 21
- **Database:** PostgreSQL with Flyway migrations
- **Job Scheduler:** JobRunR for background tasks
- **Session Management:** Spring Session JDBC
- **Security:** JWT validation, HTTP-only cookies, AES-256 encryption

---

## 3. Backend Deep Dive

### 4.1 CDS Hooks Implementation

#### Purpose
Clinical Decision Support notifications shown directly in EHR when practitioner opens patient profile.

#### Key Components

**Service Discovery** (`GET /cds-services`)
```mermaid
sequenceDiagram
    participant EHR
    participant CdsController
    participant CdsServiceProvider
    
    EHR->>CdsController: GET /cds-services
    Note over EHR,CdsController: Public endpoint (no auth)
    CdsController->>CdsServiceProvider: getAllServices()
    CdsServiceProvider-->>CdsController: List of services
    CdsController-->>EHR: JSON with available hooks
    Note over EHR: EHR configures hooks in admin panel
```

**Hook Invocation Flow**
```mermaid
sequenceDiagram
    participant EHR
    participant JwtInterceptor
    participant CdsServiceProvider
    participant RecommendationRepo
    participant DB
    
    EHR->>JwtInterceptor: POST /cds-services/osa-screener<br/>Bearer JWT
    JwtInterceptor->>JwtInterceptor: 1. Extract jku, kid from JWT
    JwtInterceptor->>JwtInterceptor: 2. Fetch JWKS from jku
    JwtInterceptor->>JwtInterceptor: 3. Validate signature
    JwtInterceptor->>TenantContext: 4. Set tenant from iss claim
    JwtInterceptor->>CdsServiceProvider: 5. Forward request
    CdsServiceProvider->>RecommendationRepo: 6. Query recommendation
    alt Recommendation exists
        RecommendationRepo-->>CdsServiceProvider: Return recommendation
    else No recommendation
        CdsServiceProvider->>CdsServiceProvider: Generate mock recommendation
    end
    CdsServiceProvider->>CdsServiceProvider: 7. Build CDS Card
    CdsServiceProvider-->>EHR: 8. Return cards array
```

**Key Files:**
- `CdsHooksController.java` - REST endpoints
- `CdsServiceProvider.java` - Business logic (494 lines)
- `JwtAuthenticationInterceptor.java` - JWT validation
- `TrustedKeyService.java` - JWKS caching
- `RecommendationService.java` - Recommendation logic

**EPIC-Specific:** Default handler at `POST /cds-services` (EPIC hits base URL instead of service-specific endpoint)

#### CDS Card Structure

```mermaid
graph TD
    Card[CDS Card]
    Card --> Summary[Summary Text]
    Card --> Indicator[Indicator: info/warning/critical]
    Card --> Source[Source: Label + Icon]
    Card --> Links[Links Array]
    
    Links --> AppLink[SMART App Link]
    AppLink --> LinkType[type: 'smart']
    AppLink --> AppContext[appContext: launch params]
    
    style Card fill:#e1f5ff
    style AppLink fill:#fff4e1
```

#### Feedback Mechanism

```mermaid
sequenceDiagram
    participant EHR
    participant CdsController
    participant CdsServiceProvider
    participant FeedbackRepo
    
    EHR->>CdsController: POST /cds-services/{id}/feedback
    Note over EHR,CdsController: Contains accepted/overridden actions
    CdsController->>CdsServiceProvider: handleServiceFeedback()
    CdsServiceProvider->>FeedbackRepo: Save feedback as JSONB
    CdsServiceProvider-->>EHR: 201 Created
```

---

### 4.2 SMART Launch Implementation

#### Purpose
Secure OAuth 2.0 confidential client flow for launching practitioner app from EHR or CDS card.

#### OAuth Flow (Confidential Client)

```mermaid
sequenceDiagram
    participant EHR
    participant Frontend
    participant LaunchController
    participant SmartAuthService
    participant SmartLaunchRepo
    participant DB
    
    EHR->>Frontend: Launch with iss + launch token
    Frontend->>LaunchController: POST /smart/launch<br/>{iss, launch}
    LaunchController->>SmartAuthService: buildAuthorizationUrl()
    SmartAuthService->>SmartAuthService: 1. Validate tenant exists
    SmartAuthService->>SmartAuthService: 2. Get App config (USER type)
    SmartAuthService->>SmartAuthService: 3. Fetch .well-known/smart-configuration
    SmartAuthService->>SmartAuthService: 4. Generate state UUID (public)
    SmartAuthService->>SmartAuthService: 5. Generate sessionSecret (private)
    SmartAuthService->>SmartAuthService: 6. Encrypt launch + sessionId
    SmartAuthService->>SmartLaunchRepo: 7. Save SmartLaunch (state, encrypted data)
    SmartAuthService-->>LaunchController: Authorization URL
    LaunchController-->>Frontend: {authorizationUrl, state}
    Frontend->>EHR: Redirect to authorizationUrl
    
    Note over EHR: User authorizes
    
    EHR->>LaunchController: GET /smart/callback?code=xxx&state=yyy
    LaunchController->>SmartAuthService: handleCallback()
    SmartAuthService->>SmartLaunchRepo: 8. Validate state
    SmartAuthService->>SmartAuthService: 9. Build JWT client assertion
    SmartAuthService->>EHR: 10. POST /oauth2/token<br/>client_assertion + code
    EHR-->>SmartAuthService: 11. Access token + refresh token
    SmartAuthService->>SmartAuthService: 12. Encrypt tokens (AES-256)
    SmartAuthService->>SmartLaunchRepo: 13. Save encrypted tokens
    SmartAuthService-->>LaunchController: Session info
    LaunchController->>LaunchController: 14. Set HTTP-only cookie<br/>SMART_SESSION_TOKEN
    LaunchController-->>Frontend: 15. Redirect with auth_success=true
```

**Security Features:**
- **Client Credentials:** Never sent to frontend, stored in `secrets.properties`
- **JWT Client Assertion:** Signs token requests with RS384 using private key
- **Encrypted Storage:** Access tokens, refresh tokens, session IDs encrypted with AES-256-GCM
- **HTTP-Only Cookies:** Session token not accessible to JavaScript (XSS protection)
- **State Parameter:** CSRF protection, one-time use
- **Session Binding:** Dual validation (cookie + HTTP session ID)

**Key Files:**
- `SmartLaunchController.java` - OAuth endpoints
- `SmartAuthService.java` - OAuth flow orchestration
- `SmartLaunchEncryptionHelper.java` - AES encryption/decryption
- `EncryptionService.java` - Cryptographic operations
- `ClientIdResolver.java` - Resolve client ID from secrets

#### Session Management

```mermaid
graph LR
    Browser[Browser] -->|HTTP-only Cookie| Backend[Backend]
    Backend -->|Validate Cookie| SessionTable[(Spring Session)]
    SessionTable -->|Lookup| SmartLaunch[(smart_launches)]
    SmartLaunch -->|Decrypt| Tokens[Access Token<br/>Refresh Token]
    
    style Browser fill:#e1ffe1
    style Backend fill:#fff4e1
    style Tokens fill:#ffe1e1
```

---

### 4.3 Bulk Export Implementation

#### Purpose
Scheduled daily export of patient group data for AI analysis, following FHIR Bulk Data Access specification.

#### Bulk Export Flow

```mermaid
sequenceDiagram
    participant Scheduler
    participant BulkExportScheduler
    participant BulkExportOrchestrator
    participant OAuthService
    participant EHR
    participant BulkStatusMonitor
    participant BulkFileDownloader
    participant FhirResourcePersister
    participant DB
    
    Note over Scheduler: Every hour
    Scheduler->>BulkExportScheduler: checkAndInitiateTenantExports(60)
    BulkExportScheduler->>BulkExportScheduler: For each tenant
    BulkExportScheduler->>BulkExportScheduler: 1. Check timezone
    BulkExportScheduler->>BulkExportScheduler: 2. Is export time?
    BulkExportScheduler->>BulkExportScheduler: 3. Already exported today?
    
    alt Export time reached
        BulkExportScheduler->>BulkExportOrchestrator: initiateBulkExport(tenant)
        BulkExportOrchestrator->>OAuthService: getAccessToken(tenant, SYSTEM app)
        OAuthService->>OAuthService: Generate JWT client assertion
        OAuthService->>EHR: POST /oauth2/token<br/>client_assertion
        EHR-->>OAuthService: Access token
        
        BulkExportOrchestrator->>EHR: POST /Group/{groupId}/$export
        Note over EHR: Async processing starts
        EHR-->>BulkExportOrchestrator: 202 Accepted<br/>Content-Location: status URL
        
        BulkExportOrchestrator->>DB: Save BulkRequest (PENDING)
        BulkExportOrchestrator->>BulkStatusMonitor: Schedule status check (30s delay)
        
        Note over BulkStatusMonitor: Wait 30s
        
        BulkStatusMonitor->>EHR: GET {statusUrl}
        alt Still processing
            EHR-->>BulkStatusMonitor: 202 Accepted<br/>X-Progress: "Processing"
            BulkStatusMonitor->>BulkStatusMonitor: Retry after 30s
        else Complete
            EHR-->>BulkStatusMonitor: 200 OK<br/>JSON with file URLs
            BulkStatusMonitor->>DB: Update status COMPLETED
            BulkStatusMonitor->>BulkFileDownloader: Download files
            
            loop For each NDJSON file
                BulkFileDownloader->>EHR: GET {fileUrl}
                EHR-->>BulkFileDownloader: NDJSON stream
                BulkFileDownloader->>FhirResourcePersister: Stream resources
                FhirResourcePersister->>DB: Batch insert FHIR resources
            end
        end
    end
```

#### Timezone-Aware Scheduling

**Problem:** Tenants in different timezones need exports at local 2 AM, not UTC 2 AM

**Solution:** Store timezone per tenant, check local time in scheduler

```mermaid
graph TD
    Start[Start Check] --> GetTenants[Get All Tenants]
    GetTenants --> Loop{For Each Tenant}
    
    Loop -->|Next| CheckEnabled{Bulk Export<br/>Enabled?}
    CheckEnabled -->|No| Skip[Skip]
    CheckEnabled -->|Yes| CheckApp{SYSTEM App<br/>Configured?}
    CheckApp -->|No| Skip
    CheckApp -->|Yes| CheckGroup{Groups<br/>Configured?}
    CheckGroup -->|No| Skip
    CheckGroup -->|Yes| GetTime[Get Tenant Local Time]
    
    GetTime --> CheckExported{Already Exported<br/>Today?}
    CheckExported -->|Yes| Skip
    CheckExported -->|No| CheckWindow{Within Export<br/>Window?}
    CheckWindow -->|No| Skip
    CheckWindow -->|Yes| Export[Initiate Export]
    
    Export --> UpdateDate[Update Last Export Date]
    UpdateDate --> Loop
    Skip --> Loop
    Loop -->|Done| End[End]
    
    style Export fill:#90EE90
    style Skip fill:#FFB6C1
```

**Configuration:**
- `tenant.timezone` - IANA timezone (e.g., "America/New_York")
- `tenant.bulkExportTime` - HH:mm format (e.g., "02:00")
- `tenant.lastBulkExportDate` - Prevent duplicate exports
- `windowMinutes` - Scheduling tolerance (default 60 min)

#### Key Components

| Component | Responsibility |
|-----------|---------------|
| `BulkExportScheduler` | Determine which tenants need exports based on timezone |
| `BulkExportOrchestrator` | Coordinate overall export process, rate limiting |
| `OAuthService` | System-level OAuth for backend-to-backend auth |
| `BulkExportHttpClient` | HTTP operations (kickoff, status polling) |
| `BulkStatusMonitor` | Poll status URL with exponential backoff |
| `BulkFileDownloader` | Stream download NDJSON files |
| `FhirResourceParser` | Parse NDJSON lines to Java objects |
| `FhirResourcePersister` | Batch insert to database |

**Exponential Backoff Strategy:**
- Initial delay: 30 seconds
- Max delay: 5 minutes
- Max retries: 20 (handles up to ~2 hours of processing)

#### Rate Limiting

**Problem:** FHIR servers limit concurrent bulk exports

**Solution:** Check for existing PENDING/IN_PROGRESS requests before kickoff

```java
// BulkExportOrchestrator.java
if (hasActiveExport(tenant)) {
    log.warn("Active export exists for tenant {}, skipping", tenant.getId());
    return null; // Rate limited
}
```

---

## 4. Frontend Architecture

### Technology Stack
- **Framework:** React 18 with TypeScript
- **State Management:** Redux Toolkit
- **UI Library:** Material-UI (MUI) v5
- **Build Tool:** Webpack 5
- **Router:** React Router v6
- **HTTP Client:** Axios


### SMART Launch Flow (Frontend)

```mermaid
sequenceDiagram
    participant EHR
    participant LaunchHandler
    participant SmartAuthService
    participant Backend
    participant Redux
    participant HomePage
    
    EHR->>LaunchHandler: Navigate with ?iss=...&launch=...
    LaunchHandler->>LaunchHandler: useEffect triggered
    LaunchHandler->>SmartAuthService: initiateLaunch({iss, launch})
    SmartAuthService->>Backend: POST /smart/launch
    Backend-->>SmartAuthService: {authorizationUrl}
    SmartAuthService-->>LaunchHandler: Authorization URL
    LaunchHandler->>EHR: window.location.href = authUrl
    
    Note over EHR: User authorizes
    
    EHR->>Backend: GET /smart/callback?code=...&state=...
    Backend->>Backend: Exchange code for token
    Backend->>Backend: Set HTTP-only cookie
    Backend-->>LaunchHandler: Redirect with ?auth_success=true&launch_context=...
    
    LaunchHandler->>LaunchHandler: isAuthSuccessInUrl() = true
    LaunchHandler->>LaunchHandler: Clean URL (preserve instance ID)
    LaunchHandler->>SmartAuthService: getSessionInfo()
    SmartAuthService->>Backend: GET /smart/session<br/>(cookies sent automatically)
    Backend-->>SmartAuthService: {patient, fhirBaseUrl, ...}
    SmartAuthService-->>LaunchHandler: Session info
    LaunchHandler->>Redux: setAuthenticated(true)
    LaunchHandler->>Redux: setSessionInfo(...)
    LaunchHandler->>HomePage: Render children
```

### Security Architecture

**No Secrets in Frontend:**
- [✗] No client ID/secret
- [✗] No access tokens
- [✗] No PKCE verifiers (confidential client doesn't use PKCE)
- [✓] Only session token (UUID) in HTTP-only cookie

**FHIR Proxy Pattern:**
```mermaid
graph LR
    Frontend[Frontend] -->|Session Cookie| Backend[Backend Proxy]
    Backend -->|Access Token| EHR[FHIR Server]
    
    Frontend -.->|NEVER| EHR
    
    style Frontend fill:#e1ffe1
    style Backend fill:#fff4e1
    style EHR fill:#e1f5ff
```

All FHIR requests go through `/api/fhir/*` proxy:
```typescript
// Frontend
const patient = await fhirClient.read('Patient', '123');

// Actually calls
// GET https://backend/api/fhir/Patient/123
// Cookie: SMART_SESSION_TOKEN=...

// Backend proxies to
// GET https://ehr.fhir.server/Patient/123
// Authorization: Bearer {access_token}
```

### EPIC Hyperspace Multi-Tab Support

**Problem:** EPIC Hyperspace shares sessionStorage across tabs, breaking standard session management

**Solution:** Instance-scoped storage keyed by URL parameter

```typescript
// URL: https://app.com/?instance=abc123
// Storage key: smart_session_abc123
const instanceId = getInstanceId(); // Returns "abc123"
scopedStorage.set('sessionToken', token); // Stores in scoped key
```

```mermaid
graph TD
    EPIC[EPIC Hyperspace] --> Tab1[Tab 1<br/>instance=abc123]
    EPIC --> Tab2[Tab 2<br/>instance=def456]
    
    Tab1 --> Storage1[sessionStorage<br/>smart_session_abc123]
    Tab2 --> Storage2[sessionStorage<br/>smart_session_def456]
    
    style Tab1 fill:#e1f5ff
    style Tab2 fill:#e1ffe1
```

#### Instance-Aware Navigation

**Problem:** Standard React Router navigation loses the `instance` query parameter, breaking patient context in EPIC Hyperspace

**Solution:** Custom navigation utilities that automatically preserve instance ID across all navigation

**Components:**

1. **`useInstanceNavigate` Hook** - For programmatic navigation
2. **`InstanceLink` Component** - For declarative navigation (link clicks)

**useInstanceNavigate Hook:**

Located: `src/hooks/useInstanceNavigate.ts`

Wraps React Router's `useNavigate` to automatically append instance ID to all navigation calls.

```typescript
// Usage in components
import { useInstanceNavigate } from '../../hooks/useInstanceNavigate';

const MyComponent = () => {
  const navigate = useInstanceNavigate(); // Instead of useNavigate()
  
  const handleClick = () => {
    // Automatically preserves instance ID
    navigate('/mock'); // Actually navigates to /mock?instance=abc123
  };
  
  return <button onClick={handleClick}>Go to Mock</button>;
};
```

**How It Works:**
```typescript
// useInstanceNavigate.ts
export const useInstanceNavigate = () => {
  const navigate = useRouterNavigate();
  const instanceNavigate = useCallback((to: To | number, options?: NavigateOptions) => {
    const instanceId = getInstanceId();
    
    if (typeof to === 'string' && instanceId) {
      const separator = to.includes('?') ? '&' : '?';
      const newTo = `${to}${separator}instance=${instanceId}`;
      navigate(newTo, options);
    } else if (typeof to === 'object' && instanceId) {
      const newTo = { ...to };
      const currentSearch = new URLSearchParams(newTo.search || '');
      currentSearch.set('instance', instanceId);
      newTo.search = currentSearch.toString();
      navigate(newTo, options);
    } else {
      navigate(to, options);
    }
  }, [navigate]);
  
  return instanceNavigate;
};
```

**InstanceLink Component:**

Located: `src/components/common/InstanceLink.tsx`

Wraps React Router's `Link` component to preserve instance ID in all anchor tags.

```typescript
// Usage in components
import { InstanceLink } from '../common/InstanceLink';

const Navigation = () => {
  return (
    <nav>
      {/* Automatically preserves instance ID */}
      <InstanceLink to="/">Home</InstanceLink>
      <InstanceLink to="/mock">Mock Page</InstanceLink>
      <InstanceLink to="/patient">Patient View</InstanceLink>
    </nav>
  );
};
```

**Navigation Pattern Comparison:**

| Scenario | [✗] Wrong (Loses Context) | [✓] Correct (Preserves Context) |
|----------|-------------------------|-------------------------------|
| **Programmatic** | `useNavigate()` | `useInstanceNavigate()` |
| **Link clicks** | `<Link to="/page">` | `<InstanceLink to="/page">` |
| **Button clicks** | `onClick={() => navigate('/page')}` | `onClick={() => navigate('/page')}` with `useInstanceNavigate` |

**Critical Rules:**
- [✓] **ALWAYS** use `useInstanceNavigate` instead of `useNavigate` from React Router
- [✓] **ALWAYS** use `InstanceLink` instead of `Link` from React Router
- [✓] **EXCEPTION:** External links (starting with `http://` or `https://`) are handled automatically
- ⚠️ **DANGER:** Using standard React Router navigation breaks EPIC multi-tab patient context

**Flow Diagram:**

```mermaid
sequenceDiagram
    participant User
    participant Component
    participant useInstanceNavigate
    participant getInstanceId
    participant Router
    participant Browser
    
    User->>Component: Clicks button
    Component->>useInstanceNavigate: navigate('/mock')
    useInstanceNavigate->>getInstanceId: Get current instance
    getInstanceId-->>useInstanceNavigate: 'abc123'
    useInstanceNavigate->>useInstanceNavigate: Append ?instance=abc123
    useInstanceNavigate->>Router: navigate('/mock?instance=abc123')
    Router->>Browser: Update URL with instance preserved
    Browser-->>Component: New page loads with patient context intact
```

**Real-World Example:**

```typescript
// HomePage.tsx - BEFORE (Bug: loses instance ID)
import { useNavigate } from 'react-router-dom';

const HomePage = () => {
  const navigate = useNavigate();
  
  return (
    <Chip 
      label="Mock FHIR Demo" 
      onClick={() => navigate('/mock')} // [✗] Loses instance ID
    />
  );
};

// HomePage.tsx - AFTER (Fixed: preserves instance ID)
import { useInstanceNavigate } from '../../hooks/useInstanceNavigate';

const HomePage = () => {
  const navigate = useInstanceNavigate();
  
  return (
    <Chip 
      label="Mock FHIR Demo" 
      onClick={() => navigate('/mock')} // [✓] Preserves instance ID
    />
  );
};
```

**Testing Instance Preservation:**

```typescript
// Check if navigation preserves instance ID
// 1. Launch app with: http://localhost:3000/?instance=test123
// 2. Navigate to different routes
// 3. Verify URL always contains ?instance=test123

// Debug helper
const DebugInstanceInfo = () => {
  const [searchParams] = useSearchParams();
  const instanceId = getInstanceId();
  
  return (
    <div style={{position: 'fixed', bottom: 0, background: 'yellow', padding: '5px'}}>
      Instance from URL: {searchParams.get('instance')} | 
      Instance from storage: {instanceId}
    </div>
  );
};
```

---

## 5. Key Concepts: Tenant, Apps, Groups, Client IDs

### Entity Relationship

```mermaid
erDiagram
    TENANT ||--o{ APP : has
    APP ||--o{ GROUP : contains
    TENANT {
        string id PK "Issuer URL (iss)"
        string fhirServer
        string type "EPIC"
        string timezone "America/New_York"
        string bulkExportTime "02:00"
        boolean bulkExportEnabled
        date lastBulkExportDate
    }
    APP {
        uuid id PK
        string tenantId FK
        string type "SYSTEM/USER/PATIENT"
        string redirectUri
        string smartLaunchUri
        string scopes
        string smartVersion
    }
    GROUP {
        string groupId PK "FHIR Group ID"
        uuid appId FK
        string name
        string description
    }
```

### Tenant

**Definition:** Represents an EPIC EHR instance (e.g., specific hospital or health system deployment)

**Key Attributes:**
- `id` - Issuer URL from EPIC's SMART configuration (also FHIR base URL)
- `type` - Set to EPIC
- `timezone` - For scheduling bulk exports at local time (e.g., "America/Chicago")
- `bulkExportTime` - HH:mm format, when to run exports in tenant's timezone
- `bulkExportEnabled` - Toggle for bulk exports

**Example:**
```json
{
  "id": "https://fhir.epic.com/interconnect-fhir-oauth/api/FHIR/R4/",
  "type": "EPIC",
  "timezone": "America/Chicago",
  "bulkExportTime": "02:00",
  "bulkExportEnabled": true
}
```

### App

**Definition:** OAuth 2.0 application configuration for a specific tenant and context

**Key Attributes:**
- `type` - Enum: SYSTEM, USER, PATIENT
  - **SYSTEM**: Backend service (bulk export), uses `system/*.read` scopes
  - **USER**: Practitioner app (launched from EHR), uses `user/*.read` scopes
  - **PATIENT**: Patient-facing app, uses `patient/*.read` scopes
- `redirectUri` - OAuth callback URL
- `smartLaunchUri` - Launch URL for SMART apps
- `scopes` - Space-separated OAuth scopes

**Example:**
```json
{
  "id": "550e8400-e29b-41d4-a716-446655440000",
  "tenantId": "https://fhir.epic.com/...",
  "type": "SYSTEM",
  "scopes": "system/Patient.read system/Observation.read system/Group.read",
  "redirectUri": null
}
```

### Group

**Definition:** FHIR Group resource ID representing a patient population for bulk export

**Key Attributes:**
- `groupId` - FHIR Group resource ID from EHR
- `appId` - Links to SYSTEM app used for export
- `name` - Human-readable name
- `description` - Purpose/notes

**Example:**
```json
{
  "groupId": "e3Y4hSDFnU9rKAa2.xELGziUy-Ykm.h1rn7LQ8XEKyc3",
  "appId": "550e8400-e29b-41d4-a716-446655440000",
  "name": "All OSA Candidates",
  "description": "Patients with high risk factors for OSA"
}
```

**FHIR Group Resource:**
```json
{
  "resourceType": "Group",
  "id": "e3Y4hSDFnU9rKAa2.xELGziUy-Ykm.h1rn7LQ8XEKyc3",
  "type": "person",
  "actual": true,
  "quantity": 1500,
  "member": [
    {"entity": {"reference": "Patient/123"}},
    {"entity": {"reference": "Patient/456"}}
  ]
}
```

### Client ID Resolution

**Problem:** Different EPIC app types (SYSTEM, USER, PATIENT) require different client IDs

**Solution:** Store in `secrets.properties`, resolve at runtime based on app type

```properties
# EPIC Client IDs
smart.epic.system.client-id=fafaba2a-d07d-41e3-85e1-4101020d10b7
smart.epic.user.client-id=abc123-user-client-id
smart.epic.patient.client-id=abc123-patient-client-id
```

**Resolution Logic:**
```mermaid
graph LR
    Request[OAuth Request] --> GetApp[Get App from DB]
    GetApp --> AppType["App.type: SYSTEM/USER/PATIENT"]
    AppType --> Resolver[ClientIdResolver]
    Resolver --> Build["Build property key"]
    Build --> Fetch[Fetch from secrets.properties]
    Fetch --> ClientId[Return Client ID]
    
    style Resolver fill:#fff4e1
    style Fetch fill:#ffe1e1
```

**Code Example:**
```java
// ClientIdResolver.java
public String resolveClientId(TenantType tenantType, AppType appType) {
    // tenantType is always EPIC
    String propertyKey = String.format(
        "smart.epic.%s.client-id",
        appType.name().toLowerCase()
    );
    return environment.getProperty(propertyKey);
}

// Usage in OAuthService
App app = getApp(tenant, AppType.SYSTEM);
String clientId = clientIdResolver.resolveClientId(
    TenantType.EPIC,
    app.getType()  // SYSTEM
);
// Returns: smart.epic.system.client-id value
```

### Relationship Flow

```mermaid
graph TD
    Tenant["Tenant: EPIC Chicago"] --> App1["App 1: SYSTEM"]
    Tenant --> App2["App 2: USER"]
    
    App1 --> Group1["Group 1: OSA Candidates"]
    App1 --> Group2["Group 2: COPD Patients"]
    
    App1 -.->|Resolves to| ClientId1["smart.epic.system.client-id"]
    App2 -.->|Resolves to| ClientId2["smart.epic.user.client-id"]
    
    Group1 -.->|Used in| BulkExport["Bulk Export to EPIC"]
    
    style Tenant fill:#e1f5ff
    style App1 fill:#f0e1ff
    style App2 fill:#fff4e1
    style Group1 fill:#e1ffe1
```

---

## 6. Database Schema

### Core Tables

```mermaid
erDiagram
    tenants ||--o{ apps : "has"
    tenants ||--o{ patients : "contains"
    tenants ||--o{ trusted_keys : "trusts"
    tenants ||--o{ bulk_requests : "initiates"
    
    apps ||--o{ groups : "defines"
    
    patients ||--o{ fhir_resources : "has"
    patients ||--o{ recommendations : "receives"
    patients ||--o{ cds_cards : "shown"
    
    cds_cards ||--o{ feedbacks : "generates"
    
    bulk_requests ||--o{ bulk_request_files : "produces"
    
    smart_launches ||--|| patients : "context"
```

**Key Tables:**
1. **tenants** - EHR system configurations
2. **apps** - OAuth app configurations (1-to-many with tenants)
3. **groups** - FHIR Group IDs for bulk export
4. **patients** - Patient records (composite key: id + tenant_id)
5. **fhir_resources** - All FHIR resources (JSONB data column)
6. **smart_launches** - OAuth session state (encrypted tokens)
7. **trusted_keys** - Cached JWKS for JWT validation
8. **recommendations** - AI-generated OSA risk assessments
9. **cds_cards** - CDS Hooks card history
10. **feedbacks** - CDS Hooks feedback from practitioners
11. **bulk_requests** - Bulk export job tracking
12. **bulk_request_files** - Individual NDJSON file downloads

### Storage Patterns

**Encrypted Columns:**
- `smart_launches.access_token` (AES-256-GCM)
- `smart_launches.refresh_token` (AES-256-GCM)
- `smart_launches.session_id` (AES-256-GCM)
- `smart_launches.launch` (AES-256-GCM)

**JSONB Columns:**
- `fhir_resources.data` - Full FHIR resource (indexed with GIN)
- `trusted_keys.jwks` - JWK Set JSON
- `feedbacks.data` - CDS Hooks feedback JSON

**Indexes:**
```sql
-- Performance-critical indexes
CREATE INDEX idx_fhir_resources_data ON fhir_resources USING GIN(data);
CREATE INDEX idx_fhir_resources_patient ON fhir_resources(patient_id, tenant_id);
CREATE INDEX idx_bulk_requests_status ON bulk_requests(status);
CREATE INDEX idx_smart_launches_session_id ON smart_launches(session_id);
```

---

## 7. Security Implementation

### Multi-Layer Security Model

```mermaid
graph TD
    subgraph "Layer 1: Authentication"
        JWT[JWT Validation<br/>CDS Hooks]
        OAuth[OAuth 2.0<br/>SMART Launch]
    end
    
    subgraph "Layer 2: Authorization"
        Scopes[OAuth Scopes]
        Tenant[Tenant Isolation]
    end
    
    subgraph "Layer 3: Data Protection"
        Encryption[AES-256 Encryption]
        Cookies[HTTP-only Cookies]
    end
    
    subgraph "Layer 4: Transport"
        TLS[TLS 1.3]
        CORS[CORS Policies]
    end
    
    JWT --> Tenant
    OAuth --> Scopes
    Scopes --> Encryption
    Tenant --> Encryption
    Encryption --> TLS
    Cookies --> TLS
    TLS --> CORS
```

### CDS Hooks Security

**JWT Validation Flow:**
1. Extract `jku` (JWK Set URL) and `kid` (Key ID) from JWT header
2. Check `trusted_keys` table for cached JWKS
3. If not cached, fetch from `jku` URL and validate it's from trusted domain
4. Extract public key matching `kid`
5. Validate signature using RS384/RS256
6. Verify `iss` claim matches configured tenant
7. Verify `aud` claim matches our service URL
8. Check `exp` (expiration time)

**Trusted Key Caching:**
```java
// TrustedKeyService.java
public JWKSet getOrFetchJwkSet(String jku, String tenantId) {
    // 1. Check cache
    Optional<TrustedKey> cached = trustedKeyRepository.findById(jku);
    if (cached.isPresent() && cached.get().isTrusted()) {
        return parseJwkSet(cached.get().getJwks());
    }
    
    // 2. Fetch from jku URL
    JWKSet jwkSet = fetchJwkSet(jku);
    
    // 3. Save to cache
    TrustedKey key = TrustedKey.builder()
        .jku(jku)
        .tenantId(tenantId)
        .jwks(jwkSet.toJSONObject())
        .trusted(true)
        .build();
    trustedKeyRepository.save(key);
    
    return jwkSet;
}
```

### SMART Launch Security

**Confidential Client Pattern:**
- Client secret never leaves backend
- JWT client assertion for token exchange (no shared secret)
- Asymmetric cryptography (RS384 signing)

**JWT Client Assertion:**
```json
{
  "header": {
    "alg": "RS384",
    "kid": "rsa-key-1",
    "typ": "JWT"
  },
  "payload": {
    "iss": "{client_id}",
    "sub": "{client_id}",
    "aud": "{token_endpoint}",
    "jti": "{uuid}",
    "exp": 1234567890,
    "iat": 1234567600
  }
}
```

**Token Storage:**
```java
// SmartLaunchEncryptionHelper.java
public void setAccessToken(SmartLaunch launch, String accessToken) {
    if (accessToken == null) {
        launch.setAccessToken(null);
        return;
    }
    String encrypted = encryptionService.encrypt(accessToken);
    launch.setAccessToken(encrypted);
}

public String getAccessToken(SmartLaunch launch) {
    String encrypted = launch.getAccessToken();
    if (encrypted == null) return null;
    return encryptionService.decrypt(encrypted);
}
```

**Encryption Configuration:**
```properties
# secrets.properties
encryption.key=<256-bit base64 encoded key>
```

**Generate encryption key:**
```bash
openssl rand -base64 32
```

### Frontend Security

**Session Cookie Configuration:**
```java
// CookieUtil.java
public static Cookie createSecureSessionCookie(String name, String value) {
    Cookie cookie = new Cookie(name, value);
    cookie.setHttpOnly(true);        // XSS protection
    cookie.setSecure(true);          // HTTPS only
    cookie.setPath("/");
    cookie.setMaxAge(3600);          // 1 hour
    cookie.setAttribute("SameSite", "Lax"); // CSRF protection
    return cookie;
}
```

**CORS Configuration:**
```java
// CorsConfig.java
@Bean
public CorsConfigurationSource corsConfigurationSource() {
    CorsConfiguration configuration = new CorsConfiguration();
    configuration.setAllowedOrigins(Arrays.asList(
        "https://apporchard.epic.com",
        "https://vendorservices.epic.com"
    ));
    configuration.setAllowedMethods(Arrays.asList("GET", "POST", "PUT", "DELETE"));
    configuration.setAllowCredentials(true); // Required for cookies
    configuration.setAllowedHeaders(Arrays.asList("*"));
    return source;
}
```

---

## 8. Important Configuration Files

### Backend Configuration

**`application.yml`**
```yaml
spring:
  datasource:
    url: jdbc:postgresql://localhost:5432/resmed_smart
    username: ${DB_USERNAME}
    password: ${DB_PASSWORD}
  
  session:
    store-type: jdbc
    timeout: 3600s
  
  flyway:
    enabled: true
    baseline-on-migrate: true

jobrunr:
  background-job-server:
    enabled: true
  dashboard:
    enabled: true
    port: 8000
```

**`secrets.properties`** (Not in version control)
```properties
# EHR Client IDs - Pattern: smart.{ehr}.{scope}.client-id
smart.epic.system.client-id=<uuid>
smart.epic.user.client-id=<uuid>
smart.cerner.system.client-id=<uuid>
smart.athena.system.client-id=<uuid>
# ... repeat for patient, cds scopes as needed

# EPIC JWT Authentication
smart.epic.jwt-private-key=-----BEGIN PRIVATE KEY-----\n<key>\n-----END PRIVATE KEY-----
smart.epic.client-secret=<secret>

# Encryption (Generate via EncryptionService.generateNewKey())
encryption.master-key=<base64-encoded-256-bit-key>
encryption.key-version=v1
smart.launch.migration.encrypt-existing-data=false

# JWKS Keys (for CDS Hooks)
jwks.public.key.path=/keys/public_key.pem
jwks.private.key.path=/keys/private_key.pem
```

### Frontend Configuration

**`environment.ts`**
```typescript
export const config = {
  backendUrl: process.env.BACKEND_URL || 'http://localhost:8080',
  debug: process.env.NODE_ENV === 'development',
  version: '1.0.0'
};
```

**`webpack.config.js`**
```javascript
module.exports = {
  devServer: {
    proxy: {
      '/api': {
        target: 'http://localhost:8080',
        changeOrigin: true
      }
    }
  }
};
```

---

## 9. Data Flow Diagrams

### Complete CDS Workflow

```mermaid
flowchart TD
    Start[Practitioner Opens<br/>Patient Chart] --> Trigger[EHR Triggers<br/>patient-view Hook]
    Trigger --> Auth[JWT Authentication]
    Auth -->|Valid| Query[Query Recommendation]
    Auth -->|Invalid| Reject[Return 401]
    
    Query -->|Exists| BuildCard[Build CDS Card]
    Query -->|Not Found| Mock[Generate Mock Card]
    
    Mock --> BuildCard
    
    BuildCard --> AddLink{Include SMART<br/>App Link?}
    AddLink -->|Yes| AddContext[Add appContext<br/>with launch params]
    AddLink -->|No| ReturnCard
    
    AddContext --> ReturnCard[Return Cards Array]
    ReturnCard --> Display[EHR Displays Card]
    
    Display --> UserAction{User Action}
    UserAction -->|Clicks Link| LaunchApp[SMART App Launch]
    UserAction -->|Accepts| SendFeedback[Send Feedback]
    UserAction -->|Dismisses| NoAction[No Feedback]
    
    LaunchApp --> OAuth[OAuth Flow]
    SendFeedback --> StoreFeedback[(Store in feedbacks)]
    
    style Auth fill:#ffe1e1
    style BuildCard fill:#e1f5ff
    style LaunchApp fill:#e1ffe1
```

### Complete Bulk Export Workflow

```mermaid
flowchart TD
    Schedule[JobRunR Scheduler<br/>Every Hour] --> Check[Check All Tenants]
    Check --> GetTime[Get Tenant<br/>Local Time]
    GetTime --> Compare{Export Time<br/>Reached?}
    
    Compare -->|No| Skip[Skip Tenant]
    Compare -->|Yes| CheckDate{Exported<br/>Today?}
    
    CheckDate -->|Yes| Skip
    CheckDate -->|No| OAuth[Get Access Token<br/>JWT Client Assertion]
    
    OAuth --> Kickoff[POST /Group/id/$export<br/>to EPIC]
    Kickoff -->|202 Accepted| SaveRequest[Save BulkRequest<br/>Status: PENDING]
    
    SaveRequest --> SchedulePoll[Schedule Status Check<br/>30 seconds later]
    
    SchedulePoll --> Wait[Wait 30s]
    Wait --> Poll[GET statusUrl from EPIC]
    
    Poll -->|202 In Progress| Backoff{Max Retries<br/>Exceeded?}
    Backoff -->|No| Wait
    Backoff -->|Yes| Failed[Mark FAILED]
    
    Poll -->|200 Complete| ParseOutput[Parse Output JSON]
    ParseOutput --> DownloadFiles[Download NDJSON Files]
    
    DownloadFiles --> Stream[Stream & Parse Lines]
    Stream --> Transform[Transform to Entities]
    Transform --> Batch[Batch Insert<br/>1000 records]
    Batch --> Persist[(Store in fhir_resources)]
    
    Persist --> UpdateStatus[Update Status:<br/>COMPLETED]
    UpdateStatus --> UpdateDate[Update lastBulkExportDate]
    
    UpdateDate --> NextTenant{More<br/>Tenants?}
    Skip --> NextTenant
    Failed --> NextTenant
    
    NextTenant -->|Yes| GetTime
    NextTenant -->|No| End[End]
    
    style OAuth fill:#ffe1e1
    style Kickoff fill:#fff4e1
    style Persist fill:#e1ffe1
    style Failed fill:#ffcccc
```

### SMART Launch with CDS Card Integration

```mermaid
sequenceDiagram
    participant Pract as Practitioner
    participant EHR
    participant CDS as CDS Service
    participant Frontend as React App
    participant Backend as Backend API
    
    Pract->>EHR: Opens patient chart
    EHR->>CDS: POST /cds-services/osa-screener<br/>(patient-view hook)
    CDS->>CDS: Validate JWT
    CDS->>CDS: Check recommendation
    CDS->>EHR: Return CDS Card with SMART link
    EHR->>Pract: Display card in UI
    
    Pract->>EHR: Click "View Details" link
    Note over EHR,Frontend: SMART Launch Begins
    
    EHR->>Frontend: Launch with iss + launch token
    Frontend->>Backend: POST /smart/launch
    Backend->>Backend: Create session, generate state
    Backend->>Frontend: Return authorization URL
    Frontend->>EHR: Redirect to authorization URL
    
    EHR->>Pract: Show consent screen
    Pract->>EHR: Approve
    
    EHR->>Backend: GET /smart/callback?code=xxx&state=yyy
    Backend->>EHR: POST /oauth2/token (JWT assertion)
    EHR->>Backend: Return access token
    Backend->>Backend: Encrypt & store token
    Backend->>Backend: Set HTTP-only cookie
    Backend->>Frontend: Redirect with auth_success=true
    
    Frontend->>Backend: GET /smart/session
    Backend->>Frontend: Return session info
    Frontend->>Frontend: Render patient data view
    
    Frontend->>Backend: GET /api/fhir/Patient/{id}
    Backend->>EHR: GET /Patient/{id}<br/>Authorization: Bearer {token}
    EHR->>Backend: Return patient FHIR resource
    Backend->>Frontend: Return patient data
    Frontend->>Pract: Display patient insights
```

---

## 10. Testing & Sandboxes

### Sandbox Environments

| Sandbox | Type | Purpose | Access |
|---------|------|---------|--------|
| MELD Community | Public | SMART launch testing | Open access |
| OS CDS Hooks Sandbox | Public | CDS Hooks testing (no SMART) | Open access |
| EPIC Vendor Services | Restricted | Full EPIC integration testing | Requires vendor agreement |

**EPIC Vendor Sandbox:**
- **Access Restrictions:** Only accessible from USA/Canada IPs, no subcontractor access (only Resmed employees)
- **Features:** Production-like environment, best CDS Hooks support, full SMART on FHIR capabilities
- **Registration:** Requires EPIC Vendor Services Agreement
- **Documentation:** Available at [EPIC on FHIR](https://fhir.epic.com)

### Testing CDS Hooks

**Discovery Endpoint:**
```bash
curl https://your-service.com/cds-services
```

**Hook Invocation:**
```bash
curl -X POST https://your-service.com/cds-services/osa-screener \
  -H "Authorization: Bearer {JWT_TOKEN}" \
  -H "Content-Type: application/json" \
  -d '{
    "hook": "patient-view",
    "hookInstance": "uuid-123",
    "context": {
      "userId": "Practitioner/123",
      "patientId": "Patient/456"
    },
    "fhirServer": "https://fhir.server.com",
    "fhirAuthorization": {
      "access_token": "token123",
      "token_type": "Bearer",
      "expires_in": 3600
    }
  }'
```

### Testing Bulk Export

**Manual Trigger:**
```bash
curl -X POST http://localhost:8080/admin/bulk/trigger/{tenantId} \
  -H "Authorization: Bearer {ADMIN_TOKEN}"
```

**Check Status:**
```bash
curl http://localhost:8080/admin/bulk/status/{bulkRequestId}
```

### Local Development Setup

```bash
# Backend
cd resmed-smart-on-fhir
mvn clean install
mvn spring-boot:run

# Frontend
cd ehr-screener-main
npm install
npm start

# Database
docker-compose up -d postgres
```

---


**CDS Hooks:**
- Hook invocation rate
- JWT validation failures
- Average response time
- Card acceptance rate (from feedback)

**SMART Launch:**
- Launch initiation rate
- OAuth callback success rate
- Session expiration rate
- Token refresh failures

**Bulk Export:**
- Export success rate per tenant
- Average export duration
- File download failures
- Resource processing rate (resources/sec)

### Logging Standards

**Log Levels:**
- `ERROR` - Failures requiring immediate attention
- `WARN` - Degraded performance, rate limiting
- `INFO` - Significant events (export started, auth success)
- `DEBUG` - Detailed flow (only in dev)

**Correlation IDs:**
```java
// CorrelationIdFilter.java
String correlationId = UUID.randomUUID().toString();
MDC.put("correlationId", correlationId);
response.setHeader("X-Correlation-ID", correlationId);
```

**Sample Logs:**
```
2024-01-15 02:00:15 INFO  [correlationId=abc123] BulkExportScheduler - Initiating bulk export for tenant https://fhir.epic.com (timezone: America/Chicago)
2024-01-15 02:00:16 INFO  [correlationId=abc123] OAuthService - Successfully obtained access token for tenant
2024-01-15 02:00:17 INFO  [correlationId=abc123] BulkExportOrchestrator - Bulk export kicked off, status URL: https://fhir.epic.com/status/xyz
```

---

## 11. Common Issues & Troubleshooting

### Issue: CDS Hook Not Triggering

**Symptoms:** EHR doesn't call CDS service when patient chart is opened

**Checklist:**
1. [✓] Service discovery returns 200 OK?
2. [✓] Service ID matches EHR configuration?
3. [✓] Hook type is "patient-view"?
4. [✓] CORS headers allow EHR origin?
5. [✓] EPIC: Default handler at POST /cds-services?

**EPIC-Specific:**
```java
// CdsHooksController.java
@PostMapping  // Required for EPIC
public CdsCardsResponse handleDefaultCdsHookRequest(...) {
    return serviceProvider.handleCdsHook("osa-screener", request);
}
```

### Issue: SMART Launch Fails with "Invalid Client"

**Symptoms:** OAuth callback returns error: "invalid_client"

**Checklist:**
1. [✓] Client ID in secrets.properties matches EPIC App Orchard registration?
2. [✓] JWT client assertion signed with correct private key?
3. [✓] JWT `iss` and `sub` match client ID exactly?
4. [✓] JWT `aud` matches EPIC token endpoint?
5. [✓] App registered in EPIC App Orchard with correct redirect URI?

**Debug:**
```java
// OAuthService.java
// Verify JWT client assertion payload
log.info("JWT iss: {}, sub: {}, aud: {}", 
    claims.getIssuer(), 
    claims.getSubject(), 
    claims.getAudience());
```

### Issue: Bulk Export Never Completes

**Symptoms:** BulkRequest stuck in IN_PROGRESS status

**Checklist:**
1. [✓] Status URL returns 202 or 200?
2. [✓] Max retries exceeded (20)?
3. [✓] Exponential backoff working?
4. [✓] Access token still valid?
5. [✓] Group ID exists on FHIR server?

**Debug Commands:**
```sql
-- Check stuck exports
SELECT uuid, tenant_id, status, created_at, updated_at 
FROM bulk_requests 
WHERE status = 'IN_PROGRESS' 
AND updated_at < NOW() - INTERVAL '2 hours';

-- Manual status check
SELECT * FROM jobrunr_jobs WHERE state = 'SCHEDULED';
```

### Issue: Frontend Shows "Session Expired"

**Symptoms:** App redirects to authentication after successful login

**Checklist:**
1. [✓] HTTP-only cookie set by backend?
2. [✓] Cookie domain matches frontend domain?
3. [✓] `withCredentials: true` in axios?
4. [✓] CORS `allowCredentials` enabled?
5. [✓] Session timeout not exceeded?

**Debug:**
```javascript
// Check cookies in browser console
document.cookie; // Won't show HTTP-only cookies (expected)

// Check Network tab
// Look for Set-Cookie header in /smart/callback response
// Look for Cookie header in /smart/session request
```

---

## 12. Future Enhancements

### Planned Features

1. **Write-back Support**
   - Create ServiceRequest in EHR when screening recommended
   - Include referral details (lab, practitioner)

2. **Real-time Recommendations**
   - First CDS invocation: Pull latest FHIR data
   - Second invocation: Show recommendation card
   - Requires reliable AI inference API

3. **Multi-Group Bulk Export**
   - Support multiple groups per tenant
   - Parallel export jobs
   - Group-specific scheduling

4. **Enhanced Feedback Analytics**
   - Dashboard for feedback patterns
   - ML model retraining based on acceptance rates
   - A/B testing for card content

### Technical Debt

1. **Tenant Onboarding UI**
   - Currently requires SQL inserts
   - Build admin portal for tenant/app/group management

2. **Secret Rotation**
   - Implement HashiCorp Vault integration
   - Automated client secret rotation

3. **Test Coverage**
   - Increase unit test coverage (currently ~60%)
   - Add integration tests for full OAuth flow
   - Contract tests for FHIR endpoints

---

## 13. Reference Links

### FHIR Standards
- [FHIR R4 Specification](https://hl7.org/fhir/R4/)
- [SMART App Launch](https://hl7.org/fhir/smart-app-launch/)
- [Bulk Data Access (Flat FHIR)](https://hl7.org/fhir/uv/bulkdata/)
- [CDS Hooks Specification](https://cds-hooks.hl7.org/)

### EPIC Documentation
- [EPIC on FHIR Portal](https://fhir.epic.com/)
- [CDS Hooks Implementation](https://fhir.epic.com/Documentation?docId=cds-hooks)
- [SMART on FHIR Guide](https://fhir.epic.com/Documentation?docId=oauth2)
- [Bulk Data Export](https://fhir.epic.com/Documentation?docId=bulkdata)
- [App Orchard (App Registration)](https://apporchard.epic.com/)
- [EPIC Vendor Services](https://vendorservices.epic.com/)

### Testing Sandboxes
- [MELD Community Sandbox](https://meld.interop.community/)
- [SMART Health IT Launcher](https://launch.smarthealthit.org/)
- [EPIC Open Sandbox](https://open.epic.com/) (Limited features)

---

## 14. Glossary

| Term | Definition |
|------|------------|
| **OSA** | Obstructive Sleep Apnea - breathing disorder during sleep |
| **DME** | Durable Medical Equipment - long-term medical devices (e.g., CPAP) |
| **CPAP** | Continuous Positive Airway Pressure - treatment device for OSA |
| **CDS Hooks** | Clinical Decision Support Hooks - specification for context-aware notifications |
| **SMART** | Substitutable Medical Applications, Reusable Technologies - standard for EHR apps |
| **FHIR** | Fast Healthcare Interoperability Resources - healthcare data exchange standard |
| **EHR** | Electronic Health Record - digital patient records system |
| **JWK** | JSON Web Key - cryptographic key in JSON format |
| **JWKS** | JSON Web Key Set - collection of JWKs |
| **JWT** | JSON Web Token - compact, URL-safe means of representing claims |
| **NDJSON** | Newline Delimited JSON - one JSON object per line |
| **PKCE** | Proof Key for Code Exchange - OAuth security extension |
| **IANA** | Internet Assigned Numbers Authority - timezone database maintainer |

---

## 15. Quick Start Guide

### For New Developers

**Day 1: Setup**
```bash
# Clone repository
git clone https://github.com/resmed/osa-scr-data-loader-service.git

# Backend setup
cd resmed-smart-on-fhir
cp src/main/resources/secrets.properties.example src/main/resources/secrets.properties
# Edit secrets.properties with real values
mvn clean install
mvn spring-boot:run

# Frontend setup (separate terminal)
cd ../ehr-screener-main
npm install
npm start

# Database (Docker)
docker-compose up -d
```

**Day 2: Understand Core Flows**
1. Read this document sections 4.1 (CDS), 4.2 (SMART Launch), 4.3 (Bulk)
2. Run through SMART launch flow using MELD sandbox
3. Trigger test CDS hook using curl

**Week 1: Make First Contribution**
1. Pick a "good first issue" from backlog
2. Run tests: `mvn test` (backend), `npm test` (frontend)
3. Create feature branch
4. Submit PR with tests

### For Project Managers

**Key Metrics Dashboard:**
- Daily bulk export success rate per tenant
- CDS hook response time (p95, p99)
- SMART launch success rate
- Patient records processed daily

**Sprint Planning:**
- **High Priority:** Ensure 99.9% uptime for CDS hooks (critical path for revenue)
- **Medium Priority:** Optimize bulk export duration
- **Low Priority:** Admin UI improvements

**Escalation Path:**
1. Backend issues → Java team lead
2. Frontend issues → React team lead
3. Integration issues → Solutions architect
4. Production incidents → DevOps on-call

---

## Document Metadata

**Version:** 1.0  
**Last Updated:** 2024-01-15  
**Maintained By:** Engineering Team  
**Review Cycle:** Quarterly  

**Change Log:**
- 2024-01-15: Initial comprehensive KT document created
- Document covers complete system as of codebase state on this date

---

*End of Knowledge Transfer Document*

