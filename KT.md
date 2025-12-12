# ResMed SMART on FHIR & CDS Hooks Platform - Knowledge Transfer

**Project**: ResMed Clinical Decision Support & SMART on FHIR Integration  
**Version**: 1.0  
**Last Updated**: December 2025  
**Status**: Production Ready

---

## Table of Contents

1. [Executive Summary](#1-executive-summary)
2. [System Architecture](#2-system-architecture)
3. [Core Components](#3-core-components)
4. [Data Flow & Integration](#4-data-flow--integration)
5. [Key Features](#5-key-features)
6. [Technology Stack](#6-technology-stack)
7. [Deployment & Operations](#7-deployment--operations)
8. [Security & Compliance](#8-security--compliance)
9. [Monitoring & Troubleshooting](#9-monitoring--troubleshooting)
10. [Development Workflow](#10-development-workflow)

---

## 1. Executive Summary

### 1.1 Project Purpose

The ResMed SMART on FHIR platform provides **real-time clinical decision support** for Obstructive Sleep Apnea (OSA) screening integrated directly into Electronic Health Record (EHR) systems. The system identifies at-risk patients and provides actionable recommendations to healthcare providers at the point of care.

### 1.2 Business Value

- **Early Detection**: Identifies OSA risk before symptoms escalate
- **Workflow Integration**: Seamless integration into existing EHR workflows
- **Provider Efficiency**: Reduces time to identify and treat at-risk patients
- **Data-Driven**: Leverages AI/ML classification for risk assessment
- **Multi-Tenant**: Supports multiple healthcare organizations globally

---

## 2. System Architecture

### 2.1 High-Level Architecture

```mermaid
graph TB
    subgraph "EHR System"
        EHR[EHR Interface]
        FHIR[FHIR Server]
    end
    
    subgraph "ResMed Platform"
        direction TB
        API[Spring Boot API]
        BG[Background Jobs<br/>JobRunr]
        
        subgraph "PostgreSQL Database"
            direction TB
            DB_CORE[Core Tables<br/>tenants, patients, smart_launches]
            DB_CACHE[Cache Tables<br/>recommendations, cds_cards]
            DB_BULK[Bulk Data Tables<br/>bulk_requests, bulk_unprocessed_fhir_resources]
        end
    end
    
    subgraph "Frontend"
        SMART[SMART App<br/>React SPA]
    end
    
    subgraph "External Services"
        AI[AI Classification<br/>Service]
    end
    
    EHR -->|CDS Hooks Call| API
    EHR -->|SMART Launch| SMART
    SMART -->|Patient Data| API
    API -->|OAuth Token| FHIR
    API -->|Queue Jobs| BG
    
    API -->|Cache Lookup| DB_CACHE
    DB_CACHE -->|< 100ms response| API
    
    BG -->|Update Cache| DB_CACHE
    BG -->|Store Sessions| DB_CORE
    BG -->|Store Raw FHIR| DB_BULK
    BG -->|Fetch Data| FHIR
    BG -->|Classify Risk| AI
    
    style API fill:#4a90e2
    style BG fill:#e67e22
    style DB_CACHE fill:#2ecc71
    style DB_CORE fill:#27ae60
    style DB_BULK fill:#16a085
    style SMART fill:#9b59b6
```

### 2.2 Component Architecture

```mermaid
graph LR
    subgraph "Backend (Java/Spring Boot)"
        direction TB
        CDS[CDS Hooks Module]
        LAUNCH[SMART Launch Module]
        BULK[Bulk Export Module]
        TENANT[Tenant Module]
        APP[App Module]
        COMMON[Common Services]
        
        CDS --> COMMON
        LAUNCH --> COMMON
        BULK --> COMMON
        TENANT --> COMMON
        APP --> COMMON
    end
    
    subgraph "Frontend (React)"
        direction TB
        UI[User Interface]
        FHIR_CLIENT[FHIR Client]
        STATE[Redux State]
        
        UI --> STATE
        FHIR_CLIENT --> STATE
    end
    
    subgraph "Data Layer"
        direction TB
        PG[(PostgreSQL)]
        FLYWAY[Flyway Migrations]
        REPO[JPA Repositories]
        
        FLYWAY --> PG
        REPO --> PG
    end
    
    Backend --> Data Layer
    Frontend --> Backend
```

---

## 3. Core Components

### 3.1 CDS Hooks Service

**Purpose**: Provide real-time clinical decision support cards within EHR workflows.

```mermaid
sequenceDiagram
    participant EHR
    participant CDS as CDS Hooks API
    participant Cache
    participant JobRunr
    participant FHIR as FHIR Server
    participant AI as AI Service
    
    EHR->>CDS: POST /cds-services/patient-view
    CDS->>Cache: Check patient state
    alt Cache Hit
        Cache-->>CDS: Return cached cards
        CDS-->>EHR: 200 OK + CDS Cards
    else Cache Miss
        CDS-->>EHR: 200 OK + Empty Cards
    end
    
    CDS->>JobRunr: Queue background job
    JobRunr->>FHIR: Fetch patient data
    FHIR-->>JobRunr: Patient bundle
    JobRunr->>AI: Classify risk
    AI-->>JobRunr: Risk assessment
    JobRunr->>Cache: Update patient state
    
    Note over EHR,AI: Next time EHR opens chart,<br/>cached cards are ready
```

**Key Features**:
- Sub-500ms response time (cached)
- Asynchronous data processing
- No prefetch (for performance)
- JWT authentication
- Retry logic with exponential backoff

**Configuration**:
```yaml
cds:
  hooks:
    - id: osa-risk-assessment
      hook: patient-view
      title: OSA Risk Assessment
      description: Identifies patients at risk for sleep apnea
```

### 3.2 SMART on FHIR App

**Purpose**: Detailed patient assessment interface launched from CDS cards.

```mermaid
sequenceDiagram
    participant User as Practitioner
    participant EHR
    participant Frontend as React App
    participant Backend as Spring Boot
    participant Auth as OAuth Server
    participant FHIR as FHIR Server
    
    User->>EHR: Click "View Details" in CDS card
    EHR->>Frontend: GET /launch?iss={fhir}&launch={token}
    Frontend->>Backend: POST /smart/launch
    Backend->>Auth: Authorize request
    Auth-->>Backend: Authorization URL
    Backend-->>Frontend: Redirect URL
    Frontend->>Auth: Redirect user
    
    User->>Auth: Authorize app
    Auth->>Backend: GET /smart/callback?code={code}&state={state}
    Backend->>Auth: Exchange code for token
    Auth-->>Backend: Access token + refresh token
    Backend->>Backend: Store session (state + cookie)
    Backend-->>Frontend: Redirect with session token
    
    Frontend->>Backend: GET /api/fhir/Patient/{id}
    Backend->>FHIR: GET Patient/{id} (with access token)
    FHIR-->>Backend: Patient resource
    Backend-->>Frontend: Patient data
```

**Session Management**:
- **Dual Tracking**: State parameter + HTTP cookie
- **Handles Multi-Tab**: Each patient chart has unique state
- **Token Storage**: Encrypted in database
- **Auto-Refresh**: Handles token expiration gracefully

**Key Endpoints**:
| Endpoint | Purpose |
|----------|---------|
| `/smart/launch` | Initiate SMART launch |
| `/smart/callback` | OAuth callback handler |
| `/api/fhir/*` | Proxied FHIR requests |
| `/smart/token/refresh` | Refresh expired tokens |
| `/smart/logout` | End session |

### 3.3 Bulk Data Export

**Purpose**: Daily sync of all patient data for comprehensive risk assessment.

```mermaid
stateDiagram-v2
    [*] --> Scheduled: Cron Trigger
    Scheduled --> CheckTenants: Every Hour
    
    CheckTenants --> EvaluateTimezone: For Each Tenant
    
    EvaluateTimezone --> SkipTenant: Not time yet
    EvaluateTimezone --> SkipTenant: Already exported today
    EvaluateTimezone --> SkipTenant: Disabled
    EvaluateTimezone --> InitiateExport: Time matches
    
    SkipTenant --> CheckTenants
    
    InitiateExport --> Kickoff: POST $export
    Kickoff --> Polling: Status = KICK_OFF
    
    Polling --> Polling: Check status URL
    Polling --> Processing: Status = COMPLETE
    
    Processing --> DownloadFile: For Each File
    DownloadFile --> ParseResources: Stream NDJSON
    ParseResources --> StoreRaw: Save to DB
    
    StoreRaw --> ProcessResources: All files complete
    ProcessResources --> UpdateCache: Transform & Classify
    UpdateCache --> [*]: Export Complete
    
    Polling --> RollbackError: Error occurred
    DownloadFile --> RollbackError: Error occurred
    ParseResources --> RollbackError: Error occurred
    
    RollbackError --> ResetStatus: Rollback transaction
    ResetStatus --> Polling: Retry
```

**Timezone-Aware Scheduling**:
```sql
-- Each tenant exports at their local time
UPDATE tenants 
SET 
    timezone = 'America/New_York',  -- IANA timezone
    bulk_export_time = '02:00',      -- Local time (HH:mm)
    bulk_export_enabled = true
WHERE id = 'tenant-123';
```

**Transaction Safety**:
- Streaming download (memory efficient)
- Automatic rollback on failure
- No partial data
- Automatic retry

### 3.4 Background Job System (JobRunr)

**Purpose**: Durable, distributed background job processing.

```mermaid
graph LR
    subgraph "Job Lifecycle"
        direction TB
        ENQUEUE[Enqueue Job]
        SCHEDULED[Scheduled]
        PROCESSING[Processing]
        SUCCESS[Succeeded]
        FAILED[Failed]
        RETRY[Retry]
        
        ENQUEUE --> SCHEDULED
        SCHEDULED --> PROCESSING
        PROCESSING --> SUCCESS
        PROCESSING --> FAILED
        FAILED --> RETRY
        RETRY --> SCHEDULED
        RETRY --> FAILED
    end
    
    subgraph "Job Types"
        CDS_JOB[Process Patient<br/>Data]
        BULK_JOB[Bulk Export<br/>Processing]
        REFRESH_JOB[Token Refresh]
    end
    
    subgraph "Storage"
        DB[(PostgreSQL<br/>Job Queue)]
    end
    
    Job Types --> Job Lifecycle
    Job Lifecycle --> Storage
```

**Key Features**:
- Persistent job queue
- Automatic retry (3 attempts)
- Exponential backoff
- Dead letter queue
- Dashboard monitoring
- Distributed execution

---

## 4. Data Flow & Integration

### 4.1 Real-Time CDS Workflow

```mermaid
sequenceDiagram
    autonumber
    participant Nurse
    participant EHR
    participant CDS as CDS API
    participant Job as JobRunr
    participant AI
    participant Cache
    
    Nurse->>EHR: Opens patient chart
    EHR->>CDS: Hook: patient-view
    CDS->>Cache: Check cache
    Cache-->>CDS: Not found
    CDS-->>EHR: Empty cards (< 500ms)
    
    par Background Processing
        CDS->>Job: Queue: fetch + classify
        Job->>EHR: Fetch patient data (FHIR)
        EHR-->>Job: Patient bundle
        Job->>AI: Classify risk
        AI-->>Job: High risk (score: 85)
        Job->>Cache: Store result
    end
    
    Note over Nurse,Cache: Later (minutes/hours)...
    
    Nurse->>EHR: Opens same patient
    EHR->>CDS: Hook: patient-view
    CDS->>Cache: Check cache
    Cache-->>CDS: High risk + cards
    CDS-->>EHR: Warning cards (< 100ms)
    
    EHR->>Nurse: Show: "High OSA Risk"
```

### 4.2 SMART App Launch Flow

```mermaid
flowchart TD
    START([User clicks CDS card link])
    
    START --> LAUNCH[Frontend: /launch?iss=...&launch=...]
    LAUNCH --> BACKEND[Backend: /smart/launch]
    BACKEND --> METADATA[Fetch EHR metadata:<br/>.well-known/smart-configuration]
    METADATA --> STATE[Generate unique state parameter]
    STATE --> AUTH_URL[Build authorization URL]
    AUTH_URL --> REDIRECT1[Redirect to EHR OAuth]
    
    REDIRECT1 --> USER_AUTH{User authorizes}
    USER_AUTH -->|Approved| CALLBACK[EHR redirects to /smart/callback]
    USER_AUTH -->|Denied| ERROR1[Show error page]
    
    CALLBACK --> EXCHANGE[Exchange code for tokens]
    EXCHANGE --> VALIDATE[Validate state parameter]
    VALIDATE --> SESSION[Create session:<br/>state + cookie → DB]
    SESSION --> ENCRYPT[Encrypt tokens]
    ENCRYPT --> REDIRECT2[Redirect to frontend<br/>with session token]
    
    REDIRECT2 --> APP[User views patient data]
    APP --> PROXY[All FHIR calls proxied<br/>through backend]
    PROXY --> TOKEN_CHECK{Token valid?}
    TOKEN_CHECK -->|Yes| FHIR_CALL[Call FHIR server]
    TOKEN_CHECK -->|Expired| REFRESH[Refresh token]
    REFRESH --> FHIR_CALL
    FHIR_CALL --> RESPONSE[Return data to frontend]
    
    style START fill:#2ecc71
    style APP fill:#3498db
    style ERROR1 fill:#e74c3c
```

### 4.3 Bulk Data Processing Pipeline

```mermaid
graph TB
    subgraph "Initiation"
        CRON[Hourly Cron Job]
        CHECK[Check All Tenants]
        FILTER{Time matches?<br/>Not exported today?<br/>Enabled?}
    end
    
    subgraph "Export Request"
        KICKOFF[POST /{tenant}/$export]
        STATUS_URL[Receive status URL]
        POLL[Poll status every 30min]
    end
    
    subgraph "File Processing"
        DOWNLOAD[Download NDJSON files]
        STREAM[Stream line by line]
        VALIDATE[Validate FHIR resources]
        STORE_RAW[Store in bulk_unprocessed_fhir_resources]
    end
    
    subgraph "Data Transformation"
        PARSE[Parse FHIR resources]
        EXTRACT[Extract patient info]
        CLASSIFY[AI classification]
        UPDATE_CACHE[Update patient state cache]
    end
    
    subgraph "Cleanup"
        DELETE_REMOTE[DELETE export from EHR]
        UPDATE_TENANT[Update last_bulk_export_date]
        LOG[Log completion]
    end
    
    CRON --> CHECK
    CHECK --> FILTER
    FILTER -->|Yes| KICKOFF
    FILTER -->|No| CHECK
    
    KICKOFF --> STATUS_URL
    STATUS_URL --> POLL
    POLL -->|Processing| POLL
    POLL -->|Complete| DOWNLOAD
    
    DOWNLOAD --> STREAM
    STREAM --> VALIDATE
    VALIDATE --> STORE_RAW
    
    STORE_RAW --> PARSE
    PARSE --> EXTRACT
    EXTRACT --> CLASSIFY
    CLASSIFY --> UPDATE_CACHE
    
    UPDATE_CACHE --> DELETE_REMOTE
    DELETE_REMOTE --> UPDATE_TENANT
    UPDATE_TENANT --> LOG
    LOG --> CHECK
    
    style CRON fill:#3498db
    style CLASSIFY fill:#e67e22
    style UPDATE_CACHE fill:#2ecc71
```

---

## 5. Key Features

### 5.1 Multi-Tenant Architecture

```mermaid
erDiagram
    TENANTS ||--o{ APPS : "has"
    TENANTS ||--o{ GROUPS : "has"
    TENANTS ||--o{ BULK_REQUESTS : "creates"
    APPS ||--o{ SMART_LAUNCHES : "initiates"
    
    TENANTS {
        string id PK "FHIR base URL"
        string type "EHR type (EPIC/CERNER)"
        string timezone "IANA timezone"
        time bulk_export_time "Local time for export"
        boolean bulk_export_enabled
        date last_bulk_export_date
    }
    
    APPS {
        uuid id PK
        string tenant_id FK
        enum type "USER/BACKEND/PATIENT"
        string redirect_uri
        string scopes
    }
    
    GROUPS {
        uuid id PK
        string tenant_id FK
        string fhir_group_id "EHR Group ID"
        string name
    }
    
    SMART_LAUNCHES {
        uuid id PK
        uuid app_id FK
        string state "OAuth state"
        string session_id "Cookie session"
        string patient_id
        bytea access_token "Encrypted"
        bytea refresh_token "Encrypted"
        timestamp expires_at
    }
    
    BULK_REQUESTS {
        uuid id PK
        string tenant_id FK
        enum status "KICK_OFF/PROCESSING/COMPLETE"
        string status_url
        timestamp created_at
    }
```

### 5.2 Security Features

| Feature | Implementation | Purpose |
|---------|----------------|---------|
| **JWT Authentication** | CDS Hooks requests verified with JWT | Trust CDS clients |
| **Token Encryption** | AES-256 encryption for tokens | Protect credentials |
| **HTTPS Only** | TLS 1.2+ required | Secure transport |
| **CORS Configuration** | Whitelist specific origins | Prevent XSS |
| **Session Management** | State + cookie dual tracking | Multi-tab safety |
| **Token Refresh** | Automatic refresh on expiration | Seamless UX |
| **Audit Logging** | All FHIR access logged | Compliance |
| **Rate Limiting** | Throttle CDS hook calls | Prevent abuse |

### 5.3 Performance Optimizations

```mermaid
graph LR
    subgraph "CDS Hooks Optimization"
        NO_PREFETCH[No Prefetch<br/>Templates]
        CACHE_FIRST[Cache-First<br/>Response]
        ASYNC[Async Background<br/>Processing]
    end
    
    subgraph "Bulk Export Optimization"
        STREAM[Streaming<br/>Downloads]
        BATCH[Batch Inserts]
        PARALLEL[Parallel File<br/>Processing]
    end
    
    subgraph "Database Optimization"
        INDEXES[Strategic<br/>Indexes]
        REPLICAS[Read<br/>Replicas]
        CONN_POOL[Connection<br/>Pooling]
    end
    
    subgraph "Application Optimization"
        STATELESS[Stateless<br/>Design]
        HORIZONTAL[Horizontal<br/>Scaling]
        JOBRUNR[Distributed<br/>Job Queue]
    end
    
    style NO_PREFETCH fill:#2ecc71
    style CACHE_FIRST fill:#2ecc71
    style STREAM fill:#3498db
    style INDEXES fill:#e67e22
```

**Performance Targets**:
- CDS Hook response: **< 500ms** (cold) / **< 100ms** (cached)
- SMART app load: **< 2 seconds**
- Bulk export processing: **1000 resources/second**
- Database query time: **< 50ms** (indexed queries)

---

## 6. Technology Stack

### 6.1 Backend Stack

```mermaid
graph TB
    subgraph "Core Framework"
        SPRING[Spring Boot 3.4.3]
        JAVA[Java 21]
    end
    
    subgraph "Data Layer"
        JPA[Spring Data JPA]
        POSTGRES[PostgreSQL 15+]
        FLYWAY[Flyway Migrations]
    end
    
    subgraph "Background Jobs"
        JOBRUNR[JobRunr 8.1.0]
    end
    
    subgraph "Security"
        OAUTH[OAuth 2.0]
        JWT[JWT/JWK]
        NIMBUS[Nimbus JOSE + JWT]
        BCRYPT[BouncyCastle Crypto]
    end
    
    subgraph "Session Management"
        SPRING_SESSION[Spring Session JDBC]
        COOKIE[HTTP Cookies]
    end
    
    subgraph "Monitoring"
        ACTUATOR[Spring Boot Actuator]
        OPENAPI[SpringDoc OpenAPI]
        JOBRUNR_UI[JobRunr Dashboard]
    end
    
    SPRING --> JPA
    SPRING --> JOBRUNR
    SPRING --> SPRING_SESSION
    SPRING --> ACTUATOR
    JPA --> POSTGRES
    POSTGRES --> FLYWAY
```

**Key Dependencies**:
```xml
<dependency>
    <groupId>org.springframework.boot</groupId>
    <artifactId>spring-boot-starter-web</artifactId>
    <version>3.4.3</version>
</dependency>
<dependency>
    <groupId>org.jobrunr</groupId>
    <artifactId>jobrunr-spring-boot-3-starter</artifactId>
    <version>8.1.0</version>
</dependency>
<dependency>
    <groupId>com.nimbusds</groupId>
    <artifactId>nimbus-jose-jwt</artifactId>
    <version>9.37.3</version>
</dependency>
```

### 6.2 Frontend Stack

```mermaid
graph LR
    subgraph "Core"
        REACT[React 18]
        TYPESCRIPT[TypeScript]
        WEBPACK[Webpack 5]
    end
    
    subgraph "State Management"
        REDUX[Redux Toolkit]
        RTK[RTK Query]
    end
    
    subgraph "UI Framework"
        MUI[Material UI]
        AURA[Aura Theme]
    end
    
    subgraph "Testing"
        JEST[Jest]
        RTL[React Testing Library]
        PLAYWRIGHT[Playwright]
    end
    
    REACT --> REDUX
    REACT --> MUI
    MUI --> AURA
    REACT --> JEST
```

**Key Dependencies**:
```json
{
  "dependencies": {
    "react": "^18.0.0",
    "@reduxjs/toolkit": "^1.9.0",
    "@mui/material": "^5.14.0",
    "aura-material-ui-themes": "^1.0.0"
  }
}
```

### 6.3 Infrastructure

| Component | Technology | Purpose |
|-----------|-----------|---------|
| **Container Platform** | Docker + Kubernetes | Application hosting |
| **Load Balancer** | AWS ALB / NGINX | Traffic distribution |
| **Database** | PostgreSQL 15 | Primary data store |
| **Static Assets** | S3 + CloudFront | Frontend hosting |
| **CI/CD** | GitHub Actions | Build & deploy |
| **Artifact Repository** | JFrog Artifactory | Docker images & JARs |
| **Monitoring** | Spring Actuator + Custom | Health checks |
| **Logging** | Logback + Centralized | Application logs |

---

## 7. Deployment & Operations

### 7.1 Deployment Pipeline

```mermaid
flowchart LR
    subgraph "Development"
        CODE[Code Commit]
        PR[Pull Request]
        REVIEW[Code Review]
    end
    
    subgraph "CI Pipeline"
        BUILD[Maven Build]
        TEST[Unit Tests]
        SONAR[SonarQube Scan]
        DOCKER[Docker Build]
    end
    
    subgraph "Artifact Storage"
        JFROG[JFrog Artifactory]
    end
    
    subgraph "CD Pipeline"
        ALPHA[Deploy to Alpha]
        DEV[Deploy to Dev]
        DIT[Deploy to DIT]
        PROD[Deploy to Production]
    end
    
    CODE --> PR
    PR --> REVIEW
    REVIEW --> BUILD
    BUILD --> TEST
    TEST --> SONAR
    SONAR --> DOCKER
    DOCKER --> JFROG
    
    JFROG --> ALPHA
    ALPHA --> DEV
    DEV --> DIT
    DIT --> PROD
    
    style CODE fill:#3498db
    style JFROG fill:#e67e22
    style PROD fill:#e74c3c
```

### 7.2 Configuration Management

**Environment Variables**:
```yaml
# Database
SPRING_DATASOURCE_URL: jdbc:postgresql://db:5432/smart_on_fhir
SPRING_DATASOURCE_USERNAME: ${DB_USER}
SPRING_DATASOURCE_PASSWORD: ${DB_PASSWORD}

# Application
SMART_BASE_URL: https://api.resmed.com
SMART_REDIRECT_URI: https://api.resmed.com/smart/callback

# Bulk Export
SMART_BULK_EXPORT_ENABLED: true
SMART_BULK_EXPORT_CHECK_CRON: "0 0 * * * *"
SMART_BULK_EXPORT_CHECK_WINDOW_MINUTES: 60

# JobRunr
JOBRUNR_DASHBOARD_ENABLED: true
JOBRUNR_BACKGROUND_JOB_SERVER_ENABLED: true
```

**Secrets Management**:
```properties
# secrets.properties (not in version control)
smart.epic.user.client-id=abc123xyz
smart.epic.backend.client-id=def456uvw
smart.cerner.user.client-id=ghi789rst

encryption.key=base64-encoded-256-bit-key
```

### 7.3 Database Management

**Flyway Migrations**:
```
src/main/resources/db/migration/
├── V1__initial_schema.sql
├── V2__add_smart_launches_table.sql
├── V3__add_bulk_export_tables.sql
├── V4__add_bulk_unprocessed_resources.sql
├── V5__add_cds_cards_table.sql
└── V6__add_timezone_aware_exports.sql
```

**Key Tables**:
```mermaid
erDiagram
    tenants ||--o{ apps : ""
    tenants ||--o{ groups : ""
    tenants ||--o{ bulk_requests : ""
    apps ||--o{ smart_launches : ""
    bulk_requests ||--o{ bulk_request_files : ""
    bulk_request_files ||--o{ bulk_unprocessed_fhir_resources : ""
    smart_launches ||--o{ recommendations : ""
    recommendations ||--o{ cds_cards : ""
    recommendations ||--o{ feedback : ""
```

### 7.4 Monitoring & Alerts

**Health Checks**:
```bash
# Application health
curl https://api.resmed.com/actuator/health

# Database connectivity
curl https://api.resmed.com/actuator/health/db

# JobRunr dashboard
https://api.resmed.com/jobrunr
```

**Key Metrics**:
| Metric | Threshold | Alert |
|--------|-----------|-------|
| CDS Hook response time | > 1 second | Warning |
| Background job failure rate | > 10% | Critical |
| Database connection pool | > 80% utilization | Warning |
| Session count | > 10,000 | Warning |
| Bulk export failures | > 5% | Critical |
| Token refresh failures | > 5% | Warning |

---

## 8. Security & Compliance

### 8.1 Security Architecture

```mermaid
graph TB
    subgraph "Network Security"
        HTTPS[HTTPS/TLS 1.3]
        CORS[CORS Policy]
        FIREWALL[Firewall Rules]
    end
    
    subgraph "Application Security"
        JWT_AUTH[JWT Authentication]
        OAUTH[OAuth 2.0]
        ENCRYPTION[Token Encryption]
        SESSION[Secure Sessions]
    end
    
    subgraph "Data Security"
        ENCRYPT_REST[Encryption at Rest]
        ENCRYPT_TRANSIT[Encryption in Transit]
        AUDIT[Audit Logging]
    end
    
    subgraph "Compliance"
        HIPAA[HIPAA Controls]
        GDPR[GDPR Controls]
        SOC2[SOC 2 Controls]
    end
    
    HTTPS --> JWT_AUTH
    JWT_AUTH --> OAUTH
    OAUTH --> SESSION
    SESSION --> ENCRYPT_REST
    
    ENCRYPT_REST --> HIPAA
    AUDIT --> HIPAA
    ENCRYPTION --> HIPAA
```

### 8.2 Data Protection

**Encryption**:
- **In Transit**: TLS 1.3 (minimum 1.2)
- **At Rest**: AES-256-GCM for tokens
- **Database**: PostgreSQL encrypted volumes
- **Backups**: Encrypted with separate keys

**Token Management**:
```java
// Access tokens encrypted before storage
@Service
public class EncryptionService {
    public String encrypt(String plaintext) {
        // AES-256-GCM encryption
        // Unique IV per encryption
        // Authentication tags
    }
    
    public String decrypt(String ciphertext) {
        // Verify authentication tag
        // Decrypt with AES-256-GCM
    }
}
```

### 8.3 Access Control

**Authentication Flow**:
1. **CDS Client → CDS Service**: JWT signature verification
2. **Frontend → Backend**: Session token (state + cookie)
3. **Backend → EHR FHIR**: OAuth 2.0 access token
4. **Backend → Bulk Export**: OAuth 2.0 client credentials

**Authorization Scopes**:
| App Type | Scopes | Purpose |
|----------|--------|---------|
| USER | `patient/*.read launch openid fhirUser` | Practitioner access |
| BACKEND | `system/*.read system/Group.read` | Bulk export access |
| PATIENT | `patient/*.read launch openid` | Patient self-access |

### 8.4 Audit & Compliance

**Audit Logging**:
```sql
CREATE TABLE audit_logs (
    id UUID PRIMARY KEY,
    timestamp TIMESTAMP NOT NULL,
    user_id VARCHAR(255),
    action VARCHAR(100) NOT NULL,
    resource_type VARCHAR(100),
    resource_id VARCHAR(255),
    ip_address INET,
    tenant_id VARCHAR(255),
    success BOOLEAN,
    details JSONB
);
```

**Logged Events**:
- CDS Hook invocations
- SMART app launches
- FHIR API calls
- Token issuance/refresh
- Bulk export operations
- Administrative actions
- Failed authentication attempts

---

## 9. Monitoring & Troubleshooting

### 9.1 Monitoring Dashboard

**JobRunr Dashboard**:
```
https://api.resmed.com/jobrunr

Metrics shown:
- Total jobs processed
- Success rate
- Failed jobs
- Job queue length
- Processing servers
- Job history
```

**Spring Actuator Endpoints**:
```bash
# Health check
GET /actuator/health

# Application info
GET /actuator/info

# Metrics
GET /actuator/metrics

# Database connection pool
GET /actuator/metrics/hikaricp.connections.active
```

### 9.2 Common Issues & Solutions

```mermaid
graph TD
    START{Issue Type}
    
    START -->|CDS Hooks| CDS_ISSUE
    START -->|SMART Launch| LAUNCH_ISSUE
    START -->|Bulk Export| BULK_ISSUE
    START -->|Performance| PERF_ISSUE
    
    CDS_ISSUE{Symptoms}
    CDS_ISSUE -->|Slow response| CACHE[Check cache hit rate]
    CDS_ISSUE -->|No cards| JOB[Check JobRunr queue]
    CDS_ISSUE -->|Auth error| JWT[Verify JWT signature]
    
    LAUNCH_ISSUE{Symptoms}
    LAUNCH_ISSUE -->|Redirect loop| STATE[Check state parameter]
    LAUNCH_ISSUE -->|Token error| TENANT[Verify tenant config]
    LAUNCH_ISSUE -->|Session lost| COOKIE[Check cookie settings]
    
    BULK_ISSUE{Symptoms}
    BULK_ISSUE -->|Not running| CRON[Check cron schedule]
    BULK_ISSUE -->|Files not processed| ROLLBACK[Check for rollback]
    BULK_ISSUE -->|Wrong time| TIMEZONE[Verify timezone config]
    
    PERF_ISSUE{Symptoms}
    PERF_ISSUE -->|Slow queries| INDEX[Add missing indexes]
    PERF_ISSUE -->|High CPU| JOBS[Scale JobRunr workers]
    PERF_ISSUE -->|Memory leak| PROFILE[Profile heap dump]
    
    style START fill:#3498db
    style CDS_ISSUE fill:#e67e22
    style LAUNCH_ISSUE fill:#9b59b6
    style BULK_ISSUE fill:#e74c3c
    style PERF_ISSUE fill:#f39c12
```

### 9.3 Troubleshooting Guide

#### Issue: CDS Hooks Not Returning Cards

**Diagnosis**:
```sql
-- Check patient state cache
SELECT * FROM recommendations 
WHERE patient_id = 'patient-123' 
ORDER BY created_at DESC LIMIT 1;

-- Check recent jobs
SELECT * FROM jobrunr_jobs 
WHERE state = 'FAILED' 
ORDER BY created_at DESC LIMIT 10;
```

**Solutions**:
1. Verify FHIR authorization token is valid
2. Check JobRunr dashboard for failed jobs
3. Review application logs for errors
4. Ensure patient has required data in FHIR

#### Issue: SMART Launch Fails

**Diagnosis**:
```sql
-- Check tenant configuration
SELECT * FROM tenants WHERE id = 'https://fhir.epic.com/...';

-- Check app configuration
SELECT * FROM apps WHERE tenant_id = '...' AND type = 'USER';

-- Check recent launches
SELECT * FROM smart_launches 
WHERE created_at > NOW() - INTERVAL '1 hour' 
ORDER BY created_at DESC;
```

**Solutions**:
1. Verify client ID in secrets.properties
2. Check redirect URI matches EHR registration
3. Ensure tenant has correct metadata endpoint
4. Verify state parameter is preserved

#### Issue: Bulk Export Not Running

**Diagnosis**:
```sql
-- Check tenant bulk export configuration
SELECT 
    id,
    timezone,
    bulk_export_time,
    bulk_export_enabled,
    last_bulk_export_date,
    TO_CHAR(NOW() AT TIME ZONE timezone, 'HH24:MI') as current_local_time
FROM tenants
WHERE bulk_export_enabled = true;

-- Check recent bulk requests
SELECT * FROM bulk_requests 
ORDER BY created_at DESC LIMIT 10;
```

**Solutions**:
1. Verify bulk_export_enabled = true
2. Check tenant has group_id
3. Verify timezone is valid IANA identifier
4. Check cron schedule in application.yml
5. Review logs for "TIMEZONE-AWARE BULK EXPORT CHECK"

#### Issue: Slow Performance

**Diagnosis**:
```sql
-- Check slow queries
SELECT 
    query,
    calls,
    total_time,
    mean_time
FROM pg_stat_statements
ORDER BY mean_time DESC
LIMIT 20;

-- Check database connections
SELECT COUNT(*) FROM pg_stat_activity 
WHERE state = 'active';

-- Check job queue length
SELECT COUNT(*) FROM jobrunr_jobs 
WHERE state = 'SCHEDULED';
```

**Solutions**:
1. Add missing database indexes
2. Increase database connection pool size
3. Scale application horizontally
4. Optimize JobRunr worker count
5. Enable database read replicas

### 9.4 Log Analysis

**Key Log Patterns**:
```bash
# CDS Hook calls
grep "CDS Hook request received" application.log

# SMART launches
grep "SMART launch initiated" application.log

# Bulk export progress
grep "TIMEZONE-AWARE BULK EXPORT" application.log

# Errors
grep "ERROR" application.log | tail -100

# Performance warnings
grep "took longer than" application.log
```

---

## 10. Development Workflow

### 10.1 Local Development Setup

**Prerequisites**:
```bash
# Required tools
- Java 21
- Maven 3.8+
- Node.js 20+
- Docker Desktop
- PostgreSQL 15+
```

**Backend Setup**:
```bash
# Clone repository
git clone https://github.com/resmed/osa-scr-data-loader-service.git
cd osa-scr-data-loader-service

# Start PostgreSQL
docker-compose up -d postgres

# Run migrations
./mvnw flyway:migrate

# Start application
./mvnw spring-boot:run -P local-h2
```

**Frontend Setup**:
```bash
cd ehr-screener-main

# Install dependencies
npm install

# Start dev server
npm start

# Run tests
npm test

# Run acceptance tests
npm run acceptance-tests
```

### 10.2 Project Structure

**Backend**:
```
resmed-smart-on-fhir/
├── src/main/java/com/resmed/smart/
│   ├── app/              # App & group management
│   ├── bulk/             # Bulk data export
│   ├── cds/              # CDS Hooks implementation
│   ├── common/           # Shared services
│   ├── launch/           # SMART launch flow
│   └── tenant/           # Multi-tenant management
├── src/main/resources/
│   ├── application.yml   # Configuration
│   ├── db/migration/     # Flyway scripts
│   └── secrets.properties # Client credentials
└── pom.xml
```

**Frontend**:
```
ehr-screener-main/
├── src/
│   ├── components/       # React components
│   ├── services/         # API services
│   ├── store/            # Redux state
│   └── utils/            # Helper functions
├── webpack/              # Build configuration
└── package.json
```

### 10.3 Development Best Practices

```mermaid
flowchart LR
    subgraph "Code Standards"
        LINT[ESLint/Checkstyle]
        FORMAT[Prettier/Spotless]
        TEST[Unit Tests]
    end
    
    subgraph "Git Workflow"
        BRANCH[Feature Branch]
        COMMIT[Conventional Commits]
        PR[Pull Request]
        REVIEW[Code Review]
    end
    
    subgraph "CI Checks"
        BUILD[Build Success]
        TESTS[Tests Pass]
        COVERAGE[Code Coverage > 80%]
        SONAR[SonarQube Quality Gate]
    end
    
    LINT --> BRANCH
    FORMAT --> BRANCH
    TEST --> BRANCH
    
    BRANCH --> COMMIT
    COMMIT --> PR
    PR --> REVIEW
    
    REVIEW --> BUILD
    BUILD --> TESTS
    TESTS --> COVERAGE
    COVERAGE --> SONAR
    
    SONAR --> MERGE[Merge to Main]
    
    style MERGE fill:#2ecc71
```

**Commit Message Format**:
```
<type>(<scope>): <subject>

Types: feat, fix, docs, refactor, test, chore
Scope: cds, smart, bulk, tenant, app
```

**Examples**:
```
feat(cds): add OSA risk calculation endpoint
fix(smart): resolve multi-tab session issue  
docs(bulk): update timezone configuration guide
refactor(tenant): simplify multi-tenant resolver
test(cds): add integration tests for patient-view hook
```

### 10.4 Testing Strategy

```mermaid
graph TB
    subgraph "Unit Tests"
        UNIT_BE[Backend Unit Tests<br/>JUnit + Mockito]
        UNIT_FE[Frontend Unit Tests<br/>Jest + RTL]
    end
    
    subgraph "Integration Tests"
        INT_BE[Backend Integration<br/>TestContainers]
        INT_FE[Frontend Integration<br/>Mock Service Worker]
    end
    
    subgraph "E2E Tests"
        E2E[Playwright Tests]
        PRISM[Prism Mock Server]
    end
    
    subgraph "Performance Tests"
        LOAD[Load Testing]
        STRESS[Stress Testing]
    end
    
    UNIT_BE --> INT_BE
    UNIT_FE --> INT_FE
    INT_BE --> E2E
    INT_FE --> E2E
    E2E --> LOAD
    E2E --> PRISM
    
    style E2E fill:#3498db
    style LOAD fill:#e67e22
```

**Test Coverage Goals**:
- Unit tests: **> 80%** coverage
- Integration tests: **All critical paths**
- E2E tests: **Key user workflows**
- Performance tests: **Load testing before production**

### 10.5 Release Process

```mermaid
stateDiagram-v2
    [*] --> Development: Feature Work
    Development --> FeatureComplete: Code Review
    FeatureComplete --> Testing: CI Passes
    Testing --> Alpha: Deploy to Alpha
    Alpha --> Dev: Smoke Tests Pass
    Dev --> DIT: Integration Tests Pass
    DIT --> UAT: Stakeholder Approval
    UAT --> Production: Release Approval
    Production --> [*]: Monitoring
    
    Testing --> Development: Tests Fail
    Alpha --> Development: Issues Found
    Dev --> Development: Integration Issues
    DIT --> Development: UAT Issues
```

**Release Checklist**:
- [ ] All tests passing
- [ ] SonarQube quality gate passed
- [ ] Security scan completed
- [ ] Database migrations tested
- [ ] Configuration updated for environment
- [ ] Rollback plan documented
- [ ] Stakeholder approval obtained
- [ ] Monitoring alerts configured
- [ ] Documentation updated
- [ ] Release notes prepared

---

## Appendix A: API Reference

### CDS Hooks Endpoints

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/cds-services` | GET | Discovery endpoint |
| `/cds-services/{id}` | POST | Invoke CDS service |
| `/cds-services/{id}/feedback` | POST | Submit feedback |

### SMART Launch Endpoints

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/smart/launch` | POST | Initiate SMART launch |
| `/smart/callback` | GET | OAuth callback handler |
| `/smart/token/refresh` | POST | Refresh access token |
| `/smart/logout` | POST | End session |

### FHIR Proxy Endpoints

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/api/fhir/{resource}` | GET | Read FHIR resource |
| `/api/fhir/{resource}/{id}` | GET | Read specific resource |
| `/api/fhir/{resource}` | POST | Create FHIR resource |

### Bulk Export Endpoints

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/bulk` | POST | Trigger bulk export |
| `/bulk/all` | POST | Export all tenants |
| `/bulk/status/{id}` | GET | Check export status |

### Administrative Endpoints

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/actuator/health` | GET | Health check |
| `/actuator/info` | GET | Application info |
| `/jobrunr` | GET | JobRunr dashboard |

---

## Appendix B: Database Schema

See `database-schema.sql` for complete schema.

**Key Tables**:
- `tenants`: Multi-tenant configuration
- `apps`: SMART app registrations
- `groups`: Patient group definitions
- `smart_launches`: Active SMART sessions
- `bulk_requests`: Bulk export jobs
- `bulk_unprocessed_fhir_resources`: Raw FHIR data
- `recommendations`: Risk assessments
- `cds_cards`: CDS cards cache
- `feedback`: User feedback on cards
- `audit_logs`: Audit trail

---

## Appendix C: Configuration Reference

### Application Properties

```yaml
# Server
server:
  port: 8080
  
# Database
spring:
  datasource:
    url: jdbc:postgresql://localhost:5432/smart_on_fhir
    username: postgres
    password: ${DB_PASSWORD}
  jpa:
    hibernate:
      ddl-auto: validate
    show-sql: false
    
# Session
spring:
  session:
    store-type: jdbc
    timeout: 30m
    
# JobRunr
jobrunr:
  background-job-server:
    enabled: true
    worker-count: 8
  dashboard:
    enabled: true
    
# SMART
smart:
  base-url: https://api.resmed.com
  redirect-uri: https://api.resmed.com/smart/callback
  bulk:
    export:
      enabled: true
      check:
        cron: "0 0 * * * *"
        window-minutes: 60
```

---

## Appendix D: Glossary

| Term | Definition |
|------|------------|
| **CDS Hooks** | Standard for clinical decision support integration |
| **SMART on FHIR** | Standard for EHR app integration |
| **FHIR** | Fast Healthcare Interoperability Resources |
| **OAuth 2.0** | Authorization framework |
| **JWT** | JSON Web Token for authentication |
| **NDJSON** | Newline-delimited JSON |
| **Bulk Data** | FHIR bulk data access specification |
| **JobRunr** | Background job processing library |
| **Tenant** | Healthcare organization/EHR instance |
| **Hook** | Specific workflow trigger point in EHR |
| **Card** | CDS recommendation display unit |
| **Prefetch** | Pre-loading FHIR data for CDS service |
| **State Parameter** | OAuth security parameter |
| **PKCE** | Proof Key for Code Exchange (OAuth) |

---

## Appendix E: Contact & Support

**Development Team**:
- Project Manager: [Contact TBD]
- Tech Lead: [Contact TBD]
- DevOps Lead: [Contact TBD]

**Resources**:
- Repository: https://github.com/resmed/osa-scr-data-loader-service
- Documentation: See `/docs` folder
- CI/CD: GitHub Actions
- Monitoring: [Dashboard URL TBD]

**External References**:
- [CDS Hooks Specification](https://cds-hooks.hl7.org/)
- [SMART App Launch](http://hl7.org/fhir/smart-app-launch/)
- [FHIR Bulk Data Access](https://hl7.org/fhir/uv/bulkdata/)
- [Epic FHIR Documentation](https://fhir.epic.com/)

---

**Document Version**: 1.0  
**Last Updated**: December 8, 2025  
**Next Review**: March 2026


