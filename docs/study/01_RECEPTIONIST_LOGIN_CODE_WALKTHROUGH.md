# 01 — Receptionist authentication and login: actual code walkthrough

Source inspection date: **2026-11-19**. Repository: `A:\CareLoop\CareLoopAI`.

This guide follows the current implementation, not a proposed authentication design. Every numbered code excerpt is taken from the indicated source file. The `number |` gutter is added for study; everything to its right is original source. Separate excerpts mean intervening unrelated lines were omitted. One explicitly identified JSX fragment is quoted from a very long source line without rewriting it.

No application module was imported or executed, no server was started, no API/database request was made, and no environment file was read for this walkthrough. Only this Markdown file was created. Names such as `password`, `access_token` and `jwt_secret_key` below are original variable/field names, **not secret values**. No credentials, token values or account records are included.

## 1. The execution path you are tracing

There is one shared login screen, not a separate receptionist login endpoint. The entered account is authenticated first; its database role determines the available application area.

| Order | Actual caller / operation | Actual next implementation |
| --- | --- | --- |
| 1 | `WelcomeScreen` login button | Expo Router opens `src/app/auth/login.tsx`. |
| 2 | `LoginScreen` input callbacks and `submit` | Calls `signIn` returned by `useDemo()`. |
| 3 | `DemoProvider` local `signIn` | Calls `apiClient.login(identifier, password)`. |
| 4 | `apiClient.login` | Calls module helper `request<T>` with JSON and POST. |
| 5 | `request<T>` | `fetch` sends `POST /api/v1/auth/login`. |
| 6 | FastAPI router + dependencies | Validates `LoginIn`, obtains `get_db()`, invokes `auth.login`. |
| 7 | `auth.login` | Normalizes identifier, queries `User`, invokes `verify_password`. |
| 8 | `verify_password` | Delegates to the configured `pwdlib` hasher's `verify`. |
| 9 | `auth.login` success | Calls `create_access_token`, builds `TokenOut`/`UserOut`. |
| 10 | `signIn` resumes | Saves the JWT through `authTokenStore.set`. |
| 11 | `signIn` local `refresh` | Calls `apiClient.state(token)` → `GET /api/v1/sync/state`. |
| 12 | `sync.state` dependencies | `get_current_user` validates JWT and reloads the active database user. |
| 13 | `build_state` → frontend `toState` | Populates `state.activeRole` and `state.currentUser`. |
| 14 | `signIn` returns to `submit` | Returns `{ ok: true, role }`; `submit` calls `router.replace('/reception')` for a receptionist. |
| 15 | `AppNavigator` | Its receptionist `Stack.Protected` guard permits the reception route. |
| 16 | `ReceptionLayout` → `ReceptionTabsLayout` | Resolves the reception index route to `ReceptionHomeScreen`. |
| 17 | `ReceptionHomeScreen.load` | Makes three authenticated workflow GET requests for waiting visits, due follow-ups and overdue follow-ups. |

The important extra step is **state synchronization before `signIn` reports success**. A successful login POST alone does not complete the frontend's `signIn` function.

## 2. Where the provider and login screen come from

### 2.1 Root provider: `RootLayout`

**File:** `src/app/_layout.tsx`. `RootLayout` wraps `AppNavigator` in `DemoProvider`, so the login screen and receptionist dashboard share the same context. Font/splash implementation is outside this authentication walkthrough.

**Original source:** [src/app/_layout.tsx](<../../src/app/_layout.tsx>), lines 32–38.

```tsx
  32 |   return (
  33 |     <GestureHandlerRootView style={{ flex: 1, backgroundColor: colors.background }}>
  34 |       <DemoProvider>
  35 |         <AppNavigator fontsReady={loaded || Boolean(error)} />
  36 |       </DemoProvider>
  37 |     </GestureHandlerRootView>
  38 |   );
```

`DemoProvider` is defined in `src/state/demo-context.tsx`. Despite the legacy name, the authentication code shown below uses the real API; the name is not evidence of mocked login.

### 2.2 Opening login: `WelcomeScreen`

**File:** `src/app/index.tsx`. `WelcomeScreen` is the exported component at line 10. Its login button pushes the actual `/auth/login` route:

**Original source:** [src/app/index.tsx](<../../src/app/index.tsx>), lines 34–39.

```tsx
  34 |             <AppButton
  35 |               icon="log-in-outline"
  36 |               onPress={() => router.push('/auth/login')}
  37 |               style={styles.loginButton}
  38 |               title="تسجيل الدخول"
  39 |             />
```

The auth area's layout is a normal nested Expo Router stack:

**Original source:** [src/app/auth/_layout.tsx](<../../src/app/auth/_layout.tsx>), lines 1–5.

```tsx
   1 | import { Stack } from 'expo-router';
   2 | 
   3 | export default function AuthLayout() {
   4 |   return <Stack screenOptions={{ headerShown: false }} />;
   5 | }
```

### 2.3 Context access: `useDemo`

**File:** `src/state/demo-context.tsx`. The context itself is created here:

**Original source:** [src/state/demo-context.tsx](<../../src/state/demo-context.tsx>), line 35.

```tsx
  35 | const DemoContext = createContext<DemoContextValue | null>(null);
```

The provider's memoized value includes the local `signIn` function. The hook returns that value:

**Original source:** [src/state/demo-context.tsx](<../../src/state/demo-context.tsx>), lines 188–197.

```tsx
 188 |     return { state, hydrated, activePatient: state.patients.find((patient) => patient.id === state.activePatientId) ?? state.patients[0] ?? emptyPatient, signIn, activatePatient, activateWithQr, logout, setAutoGreetingVoice, addPatient, invitePatient, createAppointment, updateAppointment, approveSummary, completeTask, addDocument, markNotificationRead, refreshState, resetDemo: logout };
 189 |   }, [hydrated, state]);
 190 |   return <DemoContext.Provider value={value}>{children}</DemoContext.Provider>;
 191 | }
 192 | 
 193 | export function useDemo() {
 194 |   const context = useContext(DemoContext);
 195 |   if (!context) throw new Error('useDemo must be used within DemoProvider');
 196 |   return context;
 197 | }
```

Next caller: `LoginScreen` destructures that returned `signIn`. This is a nested function supplied by React context, not an HTTP endpoint and not a method on a separately named authentication service.

## 3. React Native form: `LoginScreen` → `submit`

**File:** `src/app/auth/login.tsx`.

**Original source:** [src/app/auth/login.tsx](<../../src/app/auth/login.tsx>), lines 15–41.

```tsx
  15 | export default function LoginScreen() {
  16 |   const { signIn } = useDemo();
  17 |   const { width } = useWindowDimensions();
  18 |   const wide = width >= 900;
  19 |   const [email, setEmail] = useState('');
  20 |   const [password, setPassword] = useState('');
  21 |   const [showPassword, setShowPassword] = useState(false);
  22 |   const [loading, setLoading] = useState(false);
  23 |   const [error, setError] = useState('');
  24 | 
  25 |   const submit = async () => {
  26 |     if (!email.trim() || !password) return setError('أدخل البريد الإلكتروني وكلمة المرور.');
  27 |     setLoading(true);
  28 |     setError('');
  29 |     try {
  30 |       const result = await signIn(email.trim(), password);
  31 |       if (!result.ok || !result.role) {
  32 |         setError(result.message ?? 'تعذر تسجيل الدخول. راجع بياناتك وحاول تاني.');
  33 |         return;
  34 |       }
  35 |       router.replace(result.role === 'doctor' ? '/doctor' : result.role === 'receptionist' ? '/reception' : '/patient');
  36 |     } catch {
  37 |       setError('تعذر الاتصال بالخدمة دلوقتي. حاول تاني بعد لحظة.');
  38 |     } finally {
  39 |       setLoading(false);
  40 |     }
  41 |   };
```

Follow this code in order:

1. `email` and `password` start empty in component memory. There are no hardcoded login credentials here.
2. `submit` rejects empty input locally. Backend validation later applies the actual length/type rules.
3. `await signIn(email.trim(), password)` transfers the credentials to the context implementation in Section 4. The password is not trimmed or replaced by the frontend.
4. Failure displays the returned Arabic error and returns before explicit navigation.
5. A returned role of `'receptionist'` selects `/reception`; doctor selects `/doctor`; the remaining branch selects `/patient`.
6. `finally` stops the loading indicator on both success and failure.

### 3.1 What updates the input state and triggers submission?

The actual form wiring is:

**Original source:** [src/app/auth/login.tsx](<../../src/app/auth/login.tsx>), lines 59–80.

```tsx
  59 |           <View style={styles.field}>
  60 |             <AppText variant="label">البريد الإلكتروني</AppText>
  61 |             <GlassInput autoCapitalize="none" icon="mail-outline" keyboardType="email-address" onChangeText={setEmail} placeholder="name@example.com" style={styles.input} value={email} />
  62 |           </View>
  63 |           <View style={styles.field}>
  64 |             <AppText variant="label">كلمة المرور</AppText>
  65 |             <GlassInput
  66 |               onChangeText={setPassword}
  67 |               onSubmitEditing={() => void submit()}
  68 |               placeholder="••••••••"
  69 |               secureTextEntry={!showPassword}
  70 |               style={styles.input}
  71 |               trailing={(
  72 |                 <Pressable accessibilityRole="button" accessibilityLabel={showPassword ? 'إخفاء كلمة المرور' : 'إظهار كلمة المرور'} hitSlop={10} onPress={() => setShowPassword((value) => !value)}>
  73 |                   <Ionicons color={colors.inkMuted} name={showPassword ? 'eye-off-outline' : 'eye-outline'} size={21} />
  74 |                 </Pressable>
  75 |               )}
  76 |               value={password}
  77 |             />
  78 |           </View>
  79 |           {error ? <AppText color={colors.danger} variant="caption">{error}</AppText> : null}
  80 |           <AppButton loading={loading} onPress={() => void submit()} title="دخول" />
```

`onChangeText={setEmail}` and `onChangeText={setPassword}` update the component state. The same `submit` is triggered by the password input's `onSubmitEditing` or by the button's `onPress`.

The custom input forwards those React Native input props to the real `TextInput`:

**Original source:** [src/components/ui/glass-input.tsx](<../../src/components/ui/glass-input.tsx>), lines 15–29.

```tsx
  15 | export function GlassInput({ containerStyle, icon, trailing, style, ...inputProps }: GlassInputProps) {
  16 |   return (
  17 |     <GlassSurface style={[styles.container, containerStyle]}>
  18 |       <View style={styles.row}>
  19 |         {icon ? <Ionicons color={colors.inkMuted} name={icon} size={20} /> : trailing}
  20 |         <TextInput
  21 |           placeholderTextColor={colors.inkMuted}
  22 |           {...inputProps}
  23 |           style={[styles.input, style]}
  24 |         />
  25 |         {icon ? trailing : null}
  26 |       </View>
  27 |     </GlassSurface>
  28 |   );
  29 | }
```

The custom button forwards the handler to `Pressable` and disables that button while loading:

**Original source:** [src/components/ui/app-button.tsx](<../../src/components/ui/app-button.tsx>), lines 43–46.

```tsx
  43 |     <Pressable
  44 |       accessibilityRole="button"
  45 |       disabled={disabled || loading}
  46 |       onPress={onPress}
```

`GlassInput` and `AppButton` do not authenticate, query users, verify passwords or choose roles. They forward the callbacks defined in `LoginScreen`.

## 4. Frontend authentication coordinator: `DemoProvider.signIn`

**File:** `src/state/demo-context.tsx`. `DemoProvider` starts at line 59. The local `signIn` is declared inside its `useMemo` callback, which starts at line 81.

**Original source:** [src/state/demo-context.tsx](<../../src/state/demo-context.tsx>), lines 81–102.

```tsx
  81 |   const value = useMemo<DemoContextValue>(() => {
  82 |     const refresh = async (token: string, preferences = state.preferences) => {
  83 |       try {
  84 |         const remote = await apiClient.state(token);
  85 |         setState(toState(remote, preferences));
  86 |       } catch (error) {
  87 |         if (error && typeof error === 'object' && 'status' in error && (error as { status?: number }).status === 401) {
  88 |           await authTokenStore.clear();
  89 |           setState(emptyState);
  90 |         }
  91 |         throw error;
  92 |       }
  93 |     };
  94 |     const signIn = async (identifier: string, password: string) => {
  95 |       try {
  96 |         const result = await apiClient.login(identifier, password);
  97 |         if (result.user.role === 'patient') resetOnboardingPrompt(result.user.id);
  98 |         await authTokenStore.set(result.access_token);
  99 |         await refresh(result.access_token);
 100 |         return { ok: true, role: result.user.role };
 101 |       } catch (error) { return { ok: false, message: messageFor(error) }; }
 102 |     };
```

The direct call chain is:

- `signIn` → `apiClient.login`, defined in `src/services/api-client.ts` at lines 341–346.
- After the result arrives, `authTokenStore.set` stores `result.access_token`; the platform implementations are in Section 9.
- `signIn` → local `refresh`, defined immediately above it at lines 82–93.
- `refresh` → `apiClient.state(token)` → authenticated state request, traced in Sections 10–11.
- `setState(toState(...))` updates the shared role/account state.
- Only after `refresh` resolves does `signIn` return its success object to `LoginScreen.submit`.

The patient-only `resetOnboardingPrompt` branch does not run for receptionists. Errors from either the login POST, token storage or synchronization are caught by `signIn` and returned as `{ ok: false, message }`.

Its declared context contract is original TypeScript:

**Original source:** [src/state/demo-context.tsx](<../../src/state/demo-context.tsx>), lines 14–18.

```tsx
  14 | interface DemoContextValue {
  15 |   state: DemoState;
  16 |   hydrated: boolean;
  17 |   activePatient: Patient;
  18 |   signIn: (identifier: string, password: string) => Promise<{ ok: boolean; role?: UserRole; message?: string }>;
```

The fallback message helper is:

**Original source:** [src/state/demo-context.tsx](<../../src/state/demo-context.tsx>), lines 55–57.

```tsx
  55 | function messageFor(error: unknown) {
  56 |   return error instanceof Error && error.message ? error.message : 'تعذر تنفيذ العملية. تحقق من اتصال الخادم وحاول مرة أخرى.';
  57 | }
```

**Actual sequencing detail:** the token is stored before synchronization. This is not a transaction: a non-401 synchronization failure can return `ok: false` after the token was saved. The shown `refresh` explicitly clears both token/state for a 401; it does not clear them for every possible network/server failure.

## 5. API client: JSON POST, not OAuth2 form data

### 5.1 URL and user response type

**File:** `src/services/api-client.ts`.

**Original source:** [src/services/api-client.ts](<../../src/services/api-client.ts>), lines 7–16.

```typescript
   7 | const API_URL = (process.env.EXPO_PUBLIC_API_URL ?? 'http://localhost:8000').replace(/\/$/, '');
   8 | export const apiBaseUrl = API_URL;
   9 | 
  10 | export interface ApiUser {
  11 |   id: string;
  12 |   email: string;
  13 |   display_name: string;
  14 |   role: UserRole;
  15 |   is_active: boolean;
  16 | }
```

The base URL comes from `EXPO_PUBLIC_API_URL`, with a localhost fallback and one trailing slash removed. No actual configured host or environment-file value is reproduced here.

### 5.2 `apiClient.login`

**Original source:** [src/services/api-client.ts](<../../src/services/api-client.ts>), lines 340–346.

```typescript
 340 | export const apiClient = {
 341 |   async login(identifier: string, password: string) {
 342 |     return request<{ access_token: string; user: ApiUser }>('/api/v1/auth/login', {
 343 |       method: 'POST',
 344 |       body: JSON.stringify({ identifier, email: identifier.includes('@') ? identifier.trim().toLowerCase() : undefined, password }),
 345 |     });
 346 |   },
```

This method calls the `request<T>` helper in the **same file**:

- Endpoint: `/api/v1/auth/login`.
- HTTP method: `POST`.
- Body: `JSON.stringify` of the original fields `identifier`, optional `email`, and `password`.
- If the identifier contains `@`, `email` is also sent trimmed/lowercased. Otherwise its value is `undefined`, so `JSON.stringify` omits that property.
- No frontend-selected `role` is sent. The server determines the role from the stored user.
- The typed return includes `access_token` and `user: ApiUser`. The server additionally returns `token_type`, shown in Section 6; this frontend type simply does not declare it.

### 5.3 `request<T>` creates the HTTP request

**Original source:** [src/services/api-client.ts](<../../src/services/api-client.ts>), lines 268–285.

```typescript
 268 | async function request<T>(path: string, options: RequestInit = {}, token?: string): Promise<T> {
 269 |   const headers = new Headers(options.headers);
 270 |   if (!headers.has('Accept')) headers.set('Accept', 'application/json');
 271 |   if (options.body && !(options.body instanceof FormData) && !headers.has('Content-Type')) {
 272 |     headers.set('Content-Type', 'application/json');
 273 |   }
 274 |   if (token) headers.set('Authorization', `Bearer ${token}`);
 275 |   const response = await fetch(`${API_URL}${path}`, { ...options, headers });
 276 |   const raw = await response.text();
 277 |   let body: unknown = null;
 278 |   try {
 279 |     body = raw ? JSON.parse(raw) : null;
 280 |   } catch {
 281 |     body = raw;
 282 |   }
 283 |   if (!response.ok) {
 284 |     if (response.status === 401) await tokenStorage.clear();
 285 |     const rawDetail = typeof body === 'object' && body && 'detail' in body ? (body as { detail: unknown }).detail : null;
```

For this login call, the serialized JSON body causes the helper to set `Content-Type: application/json`. It also requests JSON with `Accept`.

`apiClient.login` does not pass a token argument to `request`, so the helper does not add a Bearer header for this call. Authentication is established by this POST; subsequent protected calls pass the returned token. `fetch` is the React Native/Web platform API, not another CareLoop function. Its network request crosses into FastAPI routing; TypeScript does not call the Python function directly.

The response is read as text and parsed as JSON. The type parameter `T` is a TypeScript compile-time contract; it is not runtime Pydantic-style validation.

## 6. FastAPI registration and request/response schemas

### 6.1 Which Python function receives the POST?

**File:** `backend/app/main.py`. The application registers the auth router:

**Original source:** [backend/app/main.py](<../../backend/app/main.py>), lines 31–32.

```python
  31 | app.include_router(health.router)
  32 | app.include_router(auth.router)
```

**File:** `backend/app/api/auth.py`. Its prefix is:

**Original source:** [backend/app/api/auth.py](<../../backend/app/api/auth.py>), line 18.

```python
  18 | router = APIRouter(prefix="/api/v1/auth", tags=["auth"])
```

The endpoint and its complete authentication body are:

**Original source:** [backend/app/api/auth.py](<../../backend/app/api/auth.py>), lines 63–72.

```python
  63 | @router.post("/login", response_model=TokenOut)
  64 | def login(payload: LoginIn, db: Session = Depends(get_db)):
  65 |     identifier = _normalize(payload.identifier or str(payload.email))
  66 |     user = db.query(User).filter(User.email == identifier).first()
  67 |     if not user:
  68 |         profiles = db.query(PatientProfile).filter(PatientProfile.phone == identifier).all()
  69 |         user = db.get(User, profiles[0].user_id) if profiles else None
  70 |     if not user or not user.is_active or not verify_password(payload.password, user.password_hash):
  71 |         raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")
  72 |     return TokenOut(access_token=create_access_token(user.id, user.role.value), user=UserOut.model_validate(user))
```

The decorator path `/login` combines with the router prefix to produce **`POST /api/v1/auth/login`**. The function is named `login`; distinguish it from the frontend method `apiClient.login` by its file.

`payload: LoginIn` is a Pydantic body model. There is no `OAuth2PasswordRequestForm`, `Form(...)`, `username` form field or frontend role selection in this endpoint. FastAPI validates the JSON body before invoking `login`.

`Depends(get_db)` tells FastAPI to supply a database session. `login` does not manually construct the dependency or call it as a regular function.

### 6.2 Exact backend data structures

**File:** `backend/app/schemas/api.py`.

**Original source:** [backend/app/schemas/api.py](<../../backend/app/schemas/api.py>), lines 8–34.

```python
   8 | class UserOut(BaseModel):
   9 |     model_config = ConfigDict(from_attributes=True)
  10 |     id: UUID
  11 |     email: EmailStr
  12 |     display_name: str
  13 |     role: str
  14 |     is_active: bool
  15 | 
  16 | 
  17 | class LoginIn(BaseModel):
  18 |     identifier: str | None = Field(default=None, min_length=3, max_length=320)
  19 |     # Accepted for clients that use an email-specific login field. Phone login
  20 |     # continues to use identifier; the server still performs the same checks.
  21 |     email: EmailStr | None = None
  22 |     password: str = Field(min_length=8, max_length=200)
  23 | 
  24 |     @model_validator(mode="after")
  25 |     def require_identifier(self):
  26 |         if not self.identifier and not self.email:
  27 |             raise ValueError("identifier or email is required")
  28 |         return self
  29 | 
  30 | 
  31 | class TokenOut(BaseModel):
  32 |     access_token: str
  33 |     token_type: str = "bearer"
  34 |     user: UserOut
```

| Structure | Meaning in this flow |
| --- | --- |
| `LoginIn.identifier` | Optional string, length 3–320. Used by the current frontend. |
| `LoginIn.email` | Optional validated email, supported alongside `identifier`. |
| `LoginIn.password` | Required string, length 8–200. No password value is shown in this guide. |
| `LoginIn.require_identifier` | Requires at least `identifier` or `email`. If both exist, endpoint code prefers `identifier`. |
| `TokenOut.access_token` | Newly signed access JWT, returned as a string. |
| `TokenOut.token_type` | Server default `'bearer'`. |
| `TokenOut.user` | `UserOut`, constructed from the stored ORM user. |
| `UserOut` | Public login fields: id, email, display name, role and active flag; it does not declare `password_hash`. |

`ConfigDict(from_attributes=True)` allows `UserOut.model_validate(user)` to read ORM attributes. This is the real login response schema, not a fabricated example JSON object.

## 7. Database session and user lookup

### 7.1 `get_db` supplies SQLAlchemy `Session`

**File:** `backend/app/db/session.py`.

**Original source:** [backend/app/db/session.py](<../../backend/app/db/session.py>), lines 40–53.

```python
  40 | engine = create_engine(
  41 |     settings.normalized_database_url,
  42 |     connect_args=_ipv4_connect_args(settings.normalized_database_url),
  43 |     pool_pre_ping=True,
  44 | )
  45 | SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
  46 | 
  47 | 
  48 | def get_db() -> Generator[Session, None, None]:
  49 |     db = SessionLocal()
  50 |     try:
  51 |         yield db
  52 |     finally:
  53 |         db.close()
```

`SessionLocal` is bound to the configured engine. FastAPI resumes `get_db`, passes the yielded `Session` into `login`, then closes the session in `finally`. The login function uses it to read; it contains no user creation or password update.

Connection configuration comes from `get_settings`, imported into this module. That helper is defined in `backend/app/core/config.py`:

**Original source:** [backend/app/core/config.py](<../../backend/app/core/config.py>), lines 122–124.

```python
 122 | @lru_cache
 123 | def get_settings() -> Settings:
 124 |     return Settings()
```

Its environment-file declaration is:

**Original source:** [backend/app/core/config.py](<../../backend/app/core/config.py>), line 80.

```python
  80 |     model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")
```

The `.env` filename above is relative to the backend process's working directory; environment variables can also supply settings. No actual connection value was inspected, so this study does not certify the running database identity. Its database URL normalization is:

**Original source:** [backend/app/core/config.py](<../../backend/app/core/config.py>), lines 98–105.

```python
  98 |     @property
  99 |     def normalized_database_url(self) -> str:
 100 |         url = self.database_url
 101 |         if url.startswith("postgresql://"):
 102 |             return url.replace("postgresql://", "postgresql+psycopg://", 1)
 103 |         if url.startswith("postgres://"):
 104 |             return url.replace("postgres://", "postgresql+psycopg://", 1)
 105 |         return url
```

The IPv4 helper referenced at `session.py:42` is defined at `session.py:13–37`; it supplies connection options for the configured PostgreSQL host. It is connection plumbing, not a password/role check. None of these modules was imported or executed to prepare this guide, because doing so can initialize settings/connection plumbing. The configured database URL and credentials are intentionally not read or copied.

### 7.2 Where does the account and receptionist role live?

**File:** `backend/app/models/entities.py`.

**Original source:** [backend/app/models/entities.py](<../../backend/app/models/entities.py>), lines 33–36.

```python
  33 | class UserRole(str, Enum):
  34 |     DOCTOR = "doctor"
  35 |     RECEPTIONIST = "receptionist"
  36 |     PATIENT = "patient"
```

**Original source:** [backend/app/models/entities.py](<../../backend/app/models/entities.py>), lines 69–78.

```python
  69 | class User(Base):
  70 |     __tablename__ = "users"
  71 |     __table_args__ = (Index("ix_users_email_lower", "email"),)
  72 |     id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
  73 |     email: Mapped[str] = mapped_column(String(320), unique=True, nullable=False)
  74 |     display_name: Mapped[str] = mapped_column(String(160), nullable=False)
  75 |     password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
  76 |     role: Mapped[UserRole] = mapped_column(SAEnum(UserRole, name="user_role"), nullable=False)
  77 |     is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
  78 |     created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
```

Receptionists are rows in the shared **`users`** table with `User.role == UserRole.RECEPTIONIST`. A receptionist is not identified by an email naming convention or by a separate receptionist authentication table. `password_hash` stores the verification hash; no stored value is included here.

### 7.3 Identifier normalization and query

**File:** `backend/app/api/auth.py`.

**Original source:** [backend/app/api/auth.py](<../../backend/app/api/auth.py>), lines 59–60.

```python
  59 | def _normalize(value: str) -> str:
  60 |     return "".join(value.strip().lower().split())
```

Read this together with the endpoint at lines 65–70 in Section 6:

1. `_normalize(payload.identifier or str(payload.email))` strips outer whitespace, lowercases and removes remaining whitespace.
2. `db.query(User).filter(User.email == identifier).first()` looks up the account by email.
3. If no email account is found, the code searches `PatientProfile.phone` and loads that profile's `User`.
4. That phone fallback is a **patient-profile** lookup, not a general receptionist phone-login implementation. The current receptionist form is email-oriented.
5. The endpoint requires an existing, active user and a successful password verification. Python's `or` expression short-circuits, so it does not read a missing user's hash.

No database record was inspected here, so this walkthrough does not assert that any particular receptionist account currently exists.

## 8. Password verification → signed JWT → login response

### 8.1 `verify_password`

**File:** `backend/app/core/security.py`.

**Original source:** [backend/app/core/security.py](<../../backend/app/core/security.py>), lines 6–11.

```python
   6 | from jose import JWTError, jwt
   7 | from pwdlib import PasswordHash
   8 | 
   9 | from app.core.config import get_settings
  10 | 
  11 | password_hash = PasswordHash.recommended()
```

**Original source:** [backend/app/core/security.py](<../../backend/app/core/security.py>), lines 18–22.

```python
  18 | def verify_password(password: str, hashed: str) -> bool:
  19 |     try:
  20 |         return password_hash.verify(password, hashed)
  21 |     except (ValueError, TypeError):
  22 |         return False
```

The endpoint calls `verify_password(payload.password, user.password_hash)`. This delegates to `pwdlib`'s recommended hasher/verifier; it does not compare the submitted password directly with the hash string and does not decrypt a password. The wrapper converts the listed value/type failures into `False`.

Unknown user, inactive account and failed verification share the endpoint's **401 `Invalid credentials`** response. The role is not checked against `'receptionist'` at the login endpoint: the same endpoint authenticates all supported account roles.

### 8.2 `create_access_token`

The successful endpoint calls this helper in the **same security module**:

**Original source:** [backend/app/core/security.py](<../../backend/app/core/security.py>), lines 25–35.

```python
  25 | def create_access_token(user_id: UUID, role: str) -> str:
  26 |     settings = get_settings()
  27 |     now = datetime.now(timezone.utc)
  28 |     payload = {
  29 |         "sub": str(user_id),
  30 |         "role": role,
  31 |         "iat": now,
  32 |         "exp": now + timedelta(minutes=settings.access_token_expire_minutes),
  33 |         "jti": str(uuid4()),
  34 |     }
  35 |     return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)
```

| JWT claim | Actual source |
| --- | --- |
| `sub` | Database `user.id`, converted to string. |
| `role` | Database `user.role.value` passed by `auth.login`. |
| `iat` | Current UTC time at creation. |
| `exp` | That time plus the configured access-token lifetime. |
| `jti` | Newly generated UUID string. |

The signing key is obtained server-side as `settings.jwt_secret_key`; its value is not shown. Signing is performed by `python-jose`'s `jwt.encode`, with the configured algorithm. Signing is not encryption of the user record: the code's payload contains the listed claims, not the password.

The source defaults for algorithm and lifetime, which can be overridden by settings, are:

**Original source:** [backend/app/core/config.py](<../../backend/app/core/config.py>), lines 14–15.

```python
  14 |     jwt_algorithm: str = "HS256"
  15 |     access_token_expire_minutes: int = 30
```

Finally, the endpoint's line 72 returns `TokenOut(access_token=..., user=UserOut.model_validate(user))`. FastAPI serializes that response under `response_model=TokenOut`. No actual token or user response is reproduced.

## 9. Frontend token processing and platform storage

The generic `request<T>` returns the parsed response at the end of its function:

**Original source:** [src/services/api-client.ts](<../../src/services/api-client.ts>), lines 327–332.

```typescript
 327 |     const error = new Error(detail) as ApiError;
 328 |     error.status = response.status;
 329 |     throw error;
 330 |   }
 331 |   return body as T;
 332 | }
```

On a successful response the error branch is skipped, and `return body as T` resolves `apiClient.login`. The suspended `signIn` from Section 4 continues with the returned token and `user.role`.

**File:** `src/services/api-client.ts`. The storage facade is:

**Original source:** [src/services/api-client.ts](<../../src/services/api-client.ts>), lines 334–338.

```typescript
 334 | export const authTokenStore = {
 335 |   get: () => tokenStorage.get(),
 336 |   set: (token: string) => tokenStorage.set(token),
 337 |   clear: () => tokenStorage.clear(),
 338 | };
```

The file imports the unified service without a platform suffix:

**Original source:** [src/services/api-client.ts](<../../src/services/api-client.ts>), line 2.

```typescript
   2 | import { tokenStorage } from '@/services/token-storage';
```

### 9.1 Android/iOS

**File:** `src/services/token-storage.native.ts`.

**Original source:** [src/services/token-storage.native.ts](<../../src/services/token-storage.native.ts>), lines 1–10.

```typescript
   1 | import * as SecureStore from 'expo-secure-store';
   2 | 
   3 | const TOKEN_KEY = 'careloop.access-token';
   4 | 
   5 | /** Native token storage for Android/iOS. The JWT never goes through AsyncStorage or logs. */
   6 | export const tokenStorage = {
   7 |   get: () => SecureStore.getItemAsync(TOKEN_KEY),
   8 |   set: (token: string) => SecureStore.setItemAsync(TOKEN_KEY, token),
   9 |   clear: () => SecureStore.deleteItemAsync(TOKEN_KEY),
  10 | };
```

The literal storage key names an entry; it is not a JWT value. Native storage uses SecureStore's get/set/delete methods. `signIn` stores the returned token, not the password.

### 9.2 Web

**File:** `src/services/token-storage.web.ts`.

**Original source:** [src/services/token-storage.web.ts](<../../src/services/token-storage.web.ts>), lines 1–17.

```typescript
   1 | let token: string | null = null;
   2 | 
   3 | /**
   4 |  * Expo Web development storage. This is intentionally memory-only: refreshing the
   5 |  * browser requires logging in again and no JWT is written to localStorage/cookies.
   6 |  */
   7 | export const tokenStorage = {
   8 |   async get() {
   9 |     return token;
  10 |   },
  11 |   async set(value: string) {
  12 |     token = value;
  13 |   },
  14 |   async clear() {
  15 |     token = null;
  16 |   },
  17 | };
```

The Web implementation uses module memory. It does not import SecureStore and does not persist a token in browser localStorage/cookies. A browser refresh loses that memory. `src/services/token-storage.ts:1–14` is the TypeScript fallback; its source comment identifies the platform modules chosen at runtime.

**Navigation does not decode the JWT in the frontend.** The immediate role returned by `signIn` comes from `result.user.role`; the protected navigator later reads synchronized state.

## 10. The second request: authenticate `/sync/state`

### 10.1 Frontend `refresh` → `apiClient.state`

`signIn` awaits the local `refresh(result.access_token)`. As shown in Section 4, `refresh` calls:

**Original source:** [src/services/api-client.ts](<../../src/services/api-client.ts>), line 359.

```typescript
 359 |   state: (token: string) => request<RemoteState>('/api/v1/sync/state', {}, token),
```

The request options are `{}`, so `fetch` uses its default GET. The token is the third argument; `request<T>` adds the Bearer header at line 274. This is **`GET /api/v1/sync/state`**, not `/auth/me`.

### 10.2 Backend `sync.state`

**File:** `backend/app/main.py`. The sync router is registered here:

**Original source:** [backend/app/main.py](<../../backend/app/main.py>), line 44.

```python
  44 | app.include_router(sync.router)
```

**File:** `backend/app/api/sync.py`.

**Original source:** [backend/app/api/sync.py](<../../backend/app/api/sync.py>), lines 1–14.

```python
   1 | from fastapi import APIRouter, Depends
   2 | from sqlalchemy.orm import Session
   3 | 
   4 | from app.api.deps import get_current_user
   5 | from app.db.session import get_db
   6 | from app.models import User
   7 | from app.services.state import build_state
   8 | 
   9 | router = APIRouter(prefix="/api/v1/sync", tags=["sync"])
  10 | 
  11 | 
  12 | @router.get("/state")
  13 | def state(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
  14 |     return build_state(db, user)
```

FastAPI resolves `get_current_user` and `get_db` before invoking this `state` endpoint. Then it passes the active stored `User` to `build_state`, defined in `backend/app/services/state.py`.

### 10.3 JWT validation and database user reload

**File:** `backend/app/api/deps.py`.

**Original source:** [backend/app/api/deps.py](<../../backend/app/api/deps.py>), lines 12–28.

```python
  12 | bearer = HTTPBearer(auto_error=False)
  13 | 
  14 | 
  15 | def get_current_user(
  16 |     credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
  17 |     db: Session = Depends(get_db),
  18 | ) -> User:
  19 |     if not credentials:
  20 |         raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")
  21 |     decoded = decode_access_token(credentials.credentials)
  22 |     if not decoded:
  23 |         raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token")
  24 |     user_id, _ = decoded
  25 |     user = db.get(User, user_id)
  26 |     if not user or not user.is_active:
  27 |         raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Account unavailable")
  28 |     return user
```

The bearer extractor reads the request's credentials. No credentials, an invalid/expired JWT, or an unavailable/inactive stored account produces 401. The dependency calls this decoder:

**Original source:** [backend/app/core/security.py](<../../backend/app/core/security.py>), lines 38–44.

```python
  38 | def decode_access_token(token: str) -> tuple[UUID, str] | None:
  39 |     settings = get_settings()
  40 |     try:
  41 |         payload = jwt.decode(token, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm])
  42 |         return UUID(str(payload["sub"])), str(payload["role"])
  43 |     except (JWTError, KeyError, ValueError, TypeError):
  44 |         return None
```

`jwt.decode` verifies the token using the server's configured key/allowed algorithm and applies JWT validation, including expiration. The wrapper requires valid `sub` and `role` values in the decoded payload and returns the user UUID plus role string, or `None` on the listed errors.

**Critical detail:** `get_current_user` assigns `user_id, _ = decoded` and reloads the database user. The token role string is not its final permission authority. Subsequent permission checks use the **current `User.role` from the database**. A signed but stale role claim does not override that stored role.

## 11. State response → shared frontend role

### 11.1 `build_state`

**File:** `backend/app/services/state.py`.

**Original source:** [backend/app/services/state.py](<../../backend/app/services/state.py>), lines 77–85.

```python
  77 | def build_state(db: Session, user: User) -> dict:
  78 |     if user.role == UserRole.DOCTOR:
  79 |         links = db.query(DoctorPatientLink).filter_by(doctor_id=user.id, is_active=True).all()
  80 |         patient_ids = [link.patient_id for link in links]
  81 |     elif user.role == UserRole.PATIENT:
  82 |         patient_record = db.query(PatientRecord).filter_by(portal_user_id=user.id).first()
  83 |         patient_ids = [patient_record.id] if patient_record else []
  84 |     else:
  85 |         patient_ids = []
```

The doctor/patient branches collect clinical patient IDs. Receptionists take the `else` branch here, leaving `patient_ids=[]`; this sync response is not the receptionist's waiting-list query.

Relevant returned identity fields are:

**Original source:** [backend/app/services/state.py](<../../backend/app/services/state.py>), lines 130–136.

```python
 130 |     notifications = db.query(Notification).filter_by(recipient_user_id=user.id).order_by(Notification.created_at.desc()).all()
 131 |     return {
 132 |         "active_role": user.role.value,
 133 |         "active_account_id": user.id,
 134 |         "active_patient_id": patient_ids[0] if patient_ids else None,
 135 |         "user": user,
 136 |         "patients": patients,
```

`active_role` is assigned from `user.role.value`. `active_account_id` is the stored account UUID. For this receptionist branch `active_patient_id` is `None`.

The remaining returned collections are built later in the same function (through line 212). With no clinical patient IDs, receptionist clinical collections in this generic state are empty; notifications are separately filtered by `recipient_user_id`. The dashboard loads its clinic workflow lists through different calls in Section 13.

**Actual serialization detail:** unlike `/auth/login`, `/sync/state` has no declared `response_model` and `build_state` returns the raw ORM `user`. Do not assume this response is filtered by `UserOut`. The `User` class includes `password_hash`, so the absence of a public output schema is a source-level data-exposure concern; TypeScript types do not remove extra wire fields. No actual response was requested or secret value inspected here. The code excerpts intentionally show the implementation rather than inventing a safer serializer.

### 11.2 Frontend `RemoteState` and `toState`

**File:** `src/services/api-client.ts`. This is the frontend's declared sync contract:

**Original source:** [src/services/api-client.ts](<../../src/services/api-client.ts>), lines 26–38.

```typescript
  26 | export interface RemoteState {
  27 |   active_role: UserRole;
  28 |   active_account_id: string;
  29 |   active_patient_id: string | null;
  30 |   user: ApiUser;
  31 |   patients: DemoState['patients'];
  32 |   appointments: DemoState['appointments'];
  33 |   visits: DemoState['visits'];
  34 |   tasks: DemoState['tasks'];
  35 |   documents: DemoState['documents'];
  36 |   prescriptions: DemoState['prescriptions'];
  37 |   notifications: DemoState['notifications'];
  38 | }
```

**File:** `src/state/demo-context.tsx`. `refresh` calls this mapper, then `setState`:

**Original source:** [src/state/demo-context.tsx](<../../src/state/demo-context.tsx>), lines 37–53.

```tsx
  37 | function toState(remote: RemoteState, preferences = emptyState.preferences): DemoState {
  38 |   return {
  39 |     ...emptyState,
  40 |     activeRole: remote.active_role,
  41 |     activeAccountId: remote.active_account_id,
  42 |     activePatientId: remote.active_patient_id ?? '',
  43 |     currentUser: { id: remote.user.id, email: remote.user.email, displayName: remote.user.display_name, role: remote.user.role, isActive: remote.user.is_active },
  44 |     preferences,
  45 |     patients: remote.patients,
  46 |     appointments: remote.appointments,
  47 |     visits: remote.visits,
  48 |     tasks: remote.tasks,
  49 |     documents: remote.documents,
  50 |     prescriptions: remote.prescriptions,
  51 |     notifications: remote.notifications,
  52 |   };
  53 | }
```

Notice the naming conversion: `active_role` → `activeRole`, `display_name` → `displayName`, `is_active` → `isActive`. The UI model for that mapped user is:

**Original source:** [src/types/index.ts](<../../src/types/index.ts>), lines 57–63.

```typescript
  57 | export interface CurrentUser {
  58 |   id: string;
  59 |   email: string;
  60 |   displayName: string;
  61 |   role: UserRole;
  62 |   isActive: boolean;
  63 | }
```

The role union used by these frontend contracts is:

**Original source:** [src/types/index.ts](<../../src/types/index.ts>), line 1.

```typescript
   1 | export type UserRole = 'doctor' | 'receptionist' | 'patient';
```

`toState` copies the role supplied by the authenticated server. It does not infer a receptionist from the email address or from a dropdown selection.

## 12. Role-based navigation → reception route

Two mechanisms cooperate; they are not the same permission check.

1. `LoginScreen.submit` explicitly calls `router.replace` using the successful login's `result.role` (Section 3, line 35).
2. `AppNavigator` permits route groups using `state.activeRole`, populated by the synchronized server response.

**File:** `src/app/_layout.tsx`.

**Original source:** [src/app/_layout.tsx](<../../src/app/_layout.tsx>), lines 41–45.

```tsx
  41 | function AppNavigator({ fontsReady }: { fontsReady: boolean }) {
  42 |   const { state, hydrated } = useDemo();
  43 |   const [splashDone, setSplashDone] = useState(false);
  44 |   const finishSplash = useCallback(() => setSplashDone(true), []);
  45 |   const ready = hydrated && fontsReady;
```

**Original source:** [src/app/_layout.tsx](<../../src/app/_layout.tsx>), lines 51–65.

```tsx
  51 |       {ready ? <Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: 'transparent' } }}>
  52 |         <Stack.Protected guard={!state.activeRole}>
  53 |           <Stack.Screen name="index" />
  54 |           <Stack.Screen name="auth" />
  55 |         </Stack.Protected>
  56 |         <Stack.Protected guard={state.activeRole === 'doctor'}>
  57 |           <Stack.Screen name="doctor" />
  58 |         </Stack.Protected>
  59 |         <Stack.Protected guard={state.activeRole === 'patient'}>
  60 |           <Stack.Screen name="patient" />
  61 |         </Stack.Protected>
  62 |         <Stack.Protected guard={state.activeRole === 'receptionist'}>
  63 |           <Stack.Screen name="reception" />
  64 |         </Stack.Protected>
  65 |       </Stack> : null}
```

The receptionist group is guarded by the exact check `state.activeRole === 'receptionist'`. Doctor and patient groups have their own guards. The stack is not rendered until hydration and font readiness allow it.

Because `refresh` calls `setState` before `signIn` returns, React may update protected navigation before the explicit `router.replace` executes. The source contains both mechanisms; it is not a single server-directed redirect.

### 12.1 Which component is `/reception`?

**File:** `src/app/reception/_layout.tsx`.

**Original source:** [src/app/reception/_layout.tsx](<../../src/app/reception/_layout.tsx>), lines 1–2.

```tsx
   1 | import { Stack } from 'expo-router';
   2 | export default function ReceptionLayout() { return <Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: 'transparent' } }} />; }
```

**File:** `src/app/reception/(tabs)/_layout.tsx`. `ReceptionTabsLayout` starts at line 6. Its registered tab screens are:

**Original source:** [src/app/reception/(tabs)/_layout.tsx](<../../src/app/reception/(tabs)/_layout.tsx>), lines 21–26.

```tsx
  21 |   })}>
  22 |     <Tabs.Screen name="index" options={{ title: 'الرئيسية' }} />
  23 |     <Tabs.Screen name="patients" options={{ title: 'المرضى' }} />
  24 |     <Tabs.Screen name="follow-ups" options={{ title: 'المتابعات' }} />
  25 |   </Tabs>;
  26 | }
```

The `(tabs)` folder is a route group, not an extra `/tabs` URL segment. Its index screen is `src/app/reception/(tabs)/index.tsx`, whose exported component is `ReceptionHomeScreen`.

## 13. Receptionist dashboard and its real protected API calls

### 13.1 `ReceptionHomeScreen` → `load`

**File:** `src/app/reception/(tabs)/index.tsx`.

**Original source:** [src/app/reception/(tabs)/index.tsx](<../../src/app/reception/(tabs)/index.tsx>), lines 14–17.

```tsx
  14 | export default function ReceptionHomeScreen() {
  15 |   const { state, logout } = useDemo(); const [waiting, setWaiting] = useState<WorkflowVisit[]>([]); const [due, setDue] = useState<WorkflowFollowUp[]>([]); const [overdue, setOverdue] = useState<WorkflowFollowUp[]>([]);
  16 |   const load = () => void authTokenStore.get().then(async (token) => { if (!token) return; const [visits, dueItems, overdueItems] = await Promise.all([apiClient.workflowVisits(token, undefined, 'waiting'), apiClient.workflowFollowUps(token, 'due'), apiClient.workflowFollowUps(token, 'overdue')]); setWaiting(visits); setDue(dueItems); setOverdue(overdueItems); }).catch(() => {});
  17 |   useEffect(load, []);
```

This component reads `state`/`logout` from `useDemo`. On mount, `useEffect(load, [])` obtains the stored token and starts three requests concurrently:

| Client method | Actual request | Dashboard state |
| --- | --- | --- |
| `workflowVisits(token, undefined, 'waiting')` | GET `/api/v1/workflow/visits?intake_status=waiting` | `waiting` |
| `workflowFollowUps(token, 'due')` | GET `/api/v1/workflow/follow-ups?bucket=due` | `due` |
| `workflowFollowUps(token, 'overdue')` | GET `/api/v1/workflow/follow-ups?bucket=overdue` | `overdue` |

The displayed account name comes from synchronized `state.currentUser.displayName`. Source line 18 is one very long JSX line; this is an **exact contiguous fragment** from that line, with unrelated JSX outside it omitted:

**Original source:** [src/app/reception/(tabs)/index.tsx](<../../src/app/reception/(tabs)/index.tsx>), line 18 (verbatim fragment).

```tsx
  18 | <AppText color={colors.textSecondary}>{state.currentUser?.displayName}</AppText><AppText variant="title">مكتب الاستقبال</AppText>
```

The client methods used by `load` are defined here:

**Original source:** [src/services/api-client.ts](<../../src/services/api-client.ts>), lines 420–425.

```typescript
 420 |   workflowVisits: (token: string, patientId?: string, intakeStatus?: string) => {
 421 |     const params = new URLSearchParams();
 422 |     if (patientId) params.set('patient_id', patientId);
 423 |     if (intakeStatus) params.set('intake_status', intakeStatus);
 424 |     return request<WorkflowVisit[]>(`/api/v1/workflow/visits${params.size ? `?${params.toString()}` : ''}`, {}, token);
 425 |   },
```

**Original source:** [src/services/api-client.ts](<../../src/services/api-client.ts>), line 436.

```typescript
 436 |   workflowFollowUps: (token: string, bucket: 'all' | 'upcoming' | 'due' | 'overdue' = 'all') => request<WorkflowFollowUp[]>(`/api/v1/workflow/follow-ups?bucket=${bucket}`, {}, token),
```

They pass the token to the same `request<T>` helper, so each receives a Bearer header. Their response declarations are original frontend types:

**Original source:** [src/services/api-client.ts](<../../src/services/api-client.ts>), lines 51–64.

```typescript
  51 | export interface WorkflowFollowUp {
  52 |   id: string; visit_id: string; patient_id: string; patient_name: string;
  53 |   doctor_id: string; doctor_name: string; scheduled_for: string;
  54 |   status: 'scheduled' | 'cancelled' | 'completed'; note: string | null;
  55 |   checked_in_visit_id: string | null;
  56 | }
  57 | export interface WorkflowVisit {
  58 |   id: string; clinic_id: string; patient_id: string; patient_name: string;
  59 |   patient_age: number | null; doctor_id: string; doctor_name: string;
  60 |   specialty: string | null; chief_complaint: string | null;
  61 |   complaint_source: string; visit_date: string;
  62 |   intake_status: 'waiting' | 'checked_in' | 'in_progress' | 'completed' | 'cancelled';
  63 |   follow_up: WorkflowFollowUp | null; prescriptions: Prescription[];
  64 | }
```

### 13.2 Server role and clinic checks

**File:** `backend/app/main.py`. The workflow router is included here:

**Original source:** [backend/app/main.py](<../../backend/app/main.py>), line 38.

```python
  38 | app.include_router(clinic_workflow.router)
```

**File:** `backend/app/api/clinic_workflow.py`.

**Original source:** [backend/app/api/clinic_workflow.py](<../../backend/app/api/clinic_workflow.py>), lines 32–39.

```python
  32 | router = APIRouter(prefix="/api/v1/workflow", tags=["clinic workflow"])
  33 | CAIRO = ZoneInfo("Africa/Cairo")
  34 | INTAKE_ROLES = {UserRole.DOCTOR, UserRole.RECEPTIONIST}
  35 | 
  36 | 
  37 | def _require_staff(user: User) -> None:
  38 |     if user.role not in INTAKE_ROLES:
  39 |         raise HTTPException(status_code=403, detail="Clinic staff access required")
```

The current dashboard uses **shared staff endpoints**: both doctor and receptionist roles are accepted by `_require_staff`. Patient accounts are rejected. Before these functions run, `Depends(get_current_user)` validates/reloads the authenticated user as shown in Section 10.

The real waiting-list function is `list_visits`:

**Original source:** [backend/app/api/clinic_workflow.py](<../../backend/app/api/clinic_workflow.py>), lines 215–231.

```python
 215 | @router.get("/visits")
 216 | def list_visits(
 217 |     patient_id: UUID | None = None,
 218 |     intake_status: str | None = Query(default=None, pattern="^(waiting|checked_in|in_progress|completed|cancelled)$"),
 219 |     user: User = Depends(get_current_user),
 220 |     db: Session = Depends(get_db),
 221 | ):
 222 |     _require_staff(user)
 223 |     clinic_id = get_staff_clinic_id(db, user.id)
 224 |     query = db.query(Visit).filter(Visit.clinic_id == clinic_id)
 225 |     if user.role == UserRole.DOCTOR:
 226 |         query = query.filter(Visit.doctor_id == user.id)
 227 |     if patient_id:
 228 |         query = query.filter(Visit.patient_id == patient_id)
 229 |     if intake_status:
 230 |         query = query.filter(Visit.intake_status == intake_status)
 231 |     return [_visit_payload(db, item) for item in query.order_by(Visit.visit_date.desc()).limit(200).all()]
```

The real due/overdue function is `list_follow_ups`:

**Original source:** [backend/app/api/clinic_workflow.py](<../../backend/app/api/clinic_workflow.py>), lines 301–321.

```python
 301 | @router.get("/follow-ups")
 302 | def list_follow_ups(
 303 |     bucket: str = Query(default="all", pattern="^(all|upcoming|due|overdue)$"),
 304 |     user: User = Depends(get_current_user),
 305 |     db: Session = Depends(get_db),
 306 | ):
 307 |     _require_staff(user)
 308 |     clinic_id = get_staff_clinic_id(db, user.id)
 309 |     query = db.query(FollowUpSchedule).filter(FollowUpSchedule.clinic_id == clinic_id, FollowUpSchedule.status == "scheduled")
 310 |     if user.role == UserRole.DOCTOR:
 311 |         query = query.filter(FollowUpSchedule.doctor_id == user.id)
 312 |     today = datetime.now(CAIRO).date()
 313 |     start = datetime.combine(today, time.min, CAIRO).astimezone(timezone.utc)
 314 |     end = start + timedelta(days=1)
 315 |     if bucket == "due":
 316 |         query = query.filter(FollowUpSchedule.scheduled_for >= start, FollowUpSchedule.scheduled_for < end)
 317 |     elif bucket == "overdue":
 318 |         query = query.filter(FollowUpSchedule.scheduled_for < start)
 319 |     elif bucket == "upcoming":
 320 |         query = query.filter(FollowUpSchedule.scheduled_for >= end)
 321 |     return [_follow_up_payload(db, item) for item in query.order_by(FollowUpSchedule.scheduled_for).limit(200).all()]
```

Both call `get_staff_clinic_id`, defined in `backend/app/api/deps.py`:

**Original source:** [backend/app/api/deps.py](<../../backend/app/api/deps.py>), lines 52–56.

```python
  52 | def get_staff_clinic_id(db: Session, user_id: UUID) -> UUID:
  53 |     membership = db.query(ClinicStaffMembership).filter_by(user_id=user_id, is_active=True).first()
  54 |     if not membership:
  55 |         raise HTTPException(status_code=403, detail="Active clinic membership required")
  56 |     return membership.clinic_id
```

Its backing relationship is:

**Original source:** [backend/app/models/entities.py](<../../backend/app/models/entities.py>), lines 88–95.

```python
  88 | class ClinicStaffMembership(Base):
  89 |     __tablename__ = "clinic_staff_memberships"
  90 |     __table_args__ = (UniqueConstraint("clinic_id", "user_id", name="uq_clinic_staff_user"),)
  91 |     id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
  92 |     clinic_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("clinics.id", ondelete="CASCADE"), nullable=False)
  93 |     user_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
  94 |     is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
  95 |     created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
```

This is distinct from the account's `User.role`: the account needs an **active clinic membership** for these clinic data endpoints. Queries are restricted to that clinic. Doctors get an additional own-doctor filter; receptionists receive the clinic scope. The login POST itself does not verify clinic membership.

The server constructs the actual serialized response dictionaries using these helpers:

**Original source:** [backend/app/api/clinic_workflow.py](<../../backend/app/api/clinic_workflow.py>), lines 98–134.

```python
  98 | def _follow_up_payload(db: Session, item: FollowUpSchedule) -> dict:
  99 |     patient = db.get(PatientRecord, item.patient_id)
 100 |     doctor = db.get(User, item.doctor_id)
 101 |     return {
 102 |         "id": str(item.id),
 103 |         "visit_id": str(item.visit_id),
 104 |         "patient_id": str(item.patient_id),
 105 |         "patient_name": patient.full_name if patient else "",
 106 |         "doctor_id": str(item.doctor_id),
 107 |         "doctor_name": doctor.display_name if doctor else "",
 108 |         "scheduled_for": item.scheduled_for.isoformat(),
 109 |         "status": item.status,
 110 |         "note": item.note,
 111 |         "checked_in_visit_id": str(item.checked_in_visit_id) if item.checked_in_visit_id else None,
 112 |     }
 113 | 
 114 | 
 115 | def _visit_payload(db: Session, visit: Visit, include_prescriptions: bool = True) -> dict:
 116 |     patient = db.get(PatientRecord, visit.patient_id)
 117 |     doctor = db.get(User, visit.doctor_id)
 118 |     follow_up = db.query(FollowUpSchedule).filter_by(visit_id=visit.id).first()
 119 |     return {
 120 |         "id": str(visit.id),
 121 |         "clinic_id": str(visit.clinic_id),
 122 |         "patient_id": str(visit.patient_id),
 123 |         "patient_name": patient.full_name if patient else "",
 124 |         "patient_age": _age(patient) if patient else None,
 125 |         "doctor_id": str(visit.doctor_id),
 126 |         "doctor_name": doctor.display_name if doctor else "",
 127 |         "specialty": visit.specialty,
 128 |         "chief_complaint": visit.chief_complaint,
 129 |         "complaint_source": visit.complaint_source,
 130 |         "visit_date": visit.visit_date.isoformat(),
 131 |         "intake_status": visit.intake_status,
 132 |         "follow_up": _follow_up_payload(db, follow_up) if follow_up else None,
 133 |         "prescriptions": _prescription_payloads(db, visit.id) if include_prescriptions else [],
 134 |     }
```

The age/prescription helpers referenced in those payload functions are display/data serializers defined earlier in the same file (`_age` at line 72 and `_prescription_payloads` at line 80); they do not perform login or grant permissions.

**Current behavior to notice:** `ReceptionHomeScreen.load` ends with `.catch(() => {})`. A failed dashboard load can leave empty arrays without a visible dashboard error. Successfully navigating to `/reception` therefore does not prove that all three clinic data requests succeeded. This walkthrough records that behavior; it changes nothing.

### 13.3 Where is the receptionist-only dependency used?

The generic role dependency is defined in `backend/app/api/deps.py`:

**Original source:** [backend/app/api/deps.py](<../../backend/app/api/deps.py>), lines 31–37.

```python
  31 | def require_role(role: UserRole):
  32 |     def dependency(user: User = Depends(get_current_user)) -> User:
  33 |         if user.role != role:
  34 |             raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions")
  35 |         return user
  36 | 
  37 |     return dependency
```

Its receptionist wrapper is:

**Original source:** [backend/app/api/deps.py](<../../backend/app/api/deps.py>), lines 48–49.

```python
  48 | def require_receptionist(user: User = Depends(require_role(UserRole.RECEPTIONIST))) -> User:
  49 |     return user
```

For example, the separate reception home endpoint explicitly depends on it:

**Original source:** [backend/app/api/reception.py](<../../backend/app/api/reception.py>), lines 63–64.

```python
  63 | @router.get("/home")
  64 | def reception_home(user: User = Depends(require_receptionist), db: Session = Depends(get_db)):
```

However, **the current `ReceptionHomeScreen.load` does not call `/api/v1/reception/home`**. The `apiClient.receptionHome` method exists at `src/services/api-client.ts:417`, but the mounted dashboard shown above calls the three `/workflow/...` requests. Do not insert `require_receptionist` into the actual login/dashboard call chain where this code does not use it.

## 14. Failure responses and Arabic messages

`request<T>` clears stored credentials on any received 401 (Section 5, line 284). These are the relevant original message branches; their preceding assistant/activation-specific branches are unrelated to login and are omitted:

**Original source:** [src/services/api-client.ts](<../../src/services/api-client.ts>), lines 312–315.

```typescript
 312 |           : response.status === 401
 313 |       ? 'البريد الإلكتروني أو رقم الهاتف أو كلمة المرور غير صحيحة.'
 314 |       : response.status === 422
 315 |         ? path.includes('/summary') ? 'راجع حقول الملخص، خاصة أسماء الأدوية والملخص العربي، ثم حاول الحفظ.' : 'البيانات المدخلة غير مكتملة أو غير صالحة.'
```

It then constructs an `ApiError` with a numeric HTTP status and throws it (Section 9, lines 327–329). `signIn` catches it and calls `messageFor`; `LoginScreen.submit` displays the returned message.

| Condition | Actual result along this path |
| --- | --- |
| Empty email/password in form | Frontend Arabic validation; no login POST from that submit. |
| Invalid `LoginIn` shape/length/email | FastAPI validation failure, normally 422; frontend generic input-validation message. |
| Missing/inactive account or invalid password | Login endpoint 401; frontend Arabic invalid-credentials message. |
| Missing/invalid/expired JWT on sync | `get_current_user` 401; stored token cleared. `refresh` also resets state for 401. |
| Wrong role on a staff/reception-only endpoint | Backend 403 from the shown role dependency/check. |
| No active clinic membership | Backend 403 from `get_staff_clinic_id`, even if login succeeded. |
| Network failure during `fetch` | Error propagates to `signIn`/`messageFor`; not an HTTP 401/422 response. |

The generic non-assistant 401 message is the same even for an expired sync token. Do not describe a more specialized expired-session message for this path than the code actually provides.

## 15. Session restoration and logout: same authentication foundation

These are not extra login endpoints. They explain what happens after closing/reopening the app and why Web refresh differs from native.

**File:** `src/state/demo-context.tsx`. The provider's initial effect is:

**Original source:** [src/state/demo-context.tsx](<../../src/state/demo-context.tsx>), lines 59–79.

```tsx
  59 | export function DemoProvider({ children }: PropsWithChildren) {
  60 |   const [state, setState] = useState<DemoState>(emptyState);
  61 |   const [hydrated, setHydrated] = useState(false);
  62 | 
  63 |   useEffect(() => {
  64 |     let mounted = true;
  65 |     void (async () => {
  66 |       try {
  67 |         const token = await authTokenStore.get();
  68 |         if (token) {
  69 |           const remote = await apiClient.state(token);
  70 |           if (mounted) setState(toState(remote));
  71 |         }
  72 |       } catch {
  73 |         await authTokenStore.clear();
  74 |       } finally {
  75 |         if (mounted) setHydrated(true);
  76 |       }
  77 |     })();
  78 |     return () => { mounted = false; };
  79 |   }, []);
```

If a token exists, initialization authenticates through `apiClient.state(token)`. On success the same `toState` mapper restores the server-selected role; on failure the token is cleared. `hydrated` becomes true in `finally`, allowing the root navigator to choose the permitted screens.

Native SecureStore can supply a persisted token. Web module memory is empty after a browser refresh, so it requires a new login. Neither branch trusts a locally saved role as sufficient authorization.

Logout is the local function used by the dashboard:

**Original source:** [src/state/demo-context.tsx](<../../src/state/demo-context.tsx>), line 121.

```tsx
 121 |     const logout = async () => { await authTokenStore.clear(); setState(emptyState); };
```

It clears the platform token store and resets context state; the root protected guards then remove authenticated routes. This function does not call a backend logout/revocation endpoint. The code shown does not invalidate an already-issued JWT server-side merely because the local UI logs out.

## 16. The three different meanings of “receptionist verified”

1. **Identity authentication:** the common login POST finds an active `users` row and verifies its password. The returned role comes from that row. No role is chosen by the form.
2. **Frontend navigation:** successful login/sync supplies a role; `submit` selects `/reception`, and `Stack.Protected` permits it only for `state.activeRole === 'receptionist'`.
3. **Server authorization:** every protected request validates the signed token and reloads the user. Reception-only routes compare the current DB role with `UserRole.RECEPTIONIST`; current dashboard workflow routes accept doctor/receptionist staff and require active clinic membership. A changed UI state or generated role string cannot bypass those server checks.

Only source inspection was performed. The excerpts and file locations were checked against source text; no login, JWT creation, password verification, DNS resolution, database query, application startup or test execution was performed for this study file.

## 17. Open these actual source files in VS Code, in this order

1. [src/app/_layout.tsx](<../../src/app/_layout.tsx>) — `RootLayout` (24), `AppNavigator` (41): provider and protected route groups.
2. [src/app/index.tsx](<../../src/app/index.tsx>) — `WelcomeScreen` (10), login navigation (34–39).
3. [src/app/auth/_layout.tsx](<../../src/app/auth/_layout.tsx>) — `AuthLayout` (3): nested auth stack.
4. [src/app/auth/login.tsx](<../../src/app/auth/login.tsx>) — `LoginScreen` (15), local `submit` (25), field/button handlers (59–80).
5. [src/components/ui/glass-input.tsx](<../../src/components/ui/glass-input.tsx>) — `GlassInput` (15): props forwarded to `TextInput`.
6. [src/components/ui/app-button.tsx](<../../src/components/ui/app-button.tsx>) — `AppButton` (25), `Pressable` handler/disabled state (43–46).
7. [src/state/demo-context.tsx](<../../src/state/demo-context.tsx>) — `DemoProvider` (59), `refresh` (82), `signIn` (94), `toState` (37), `useDemo` (193).
8. [src/services/api-client.ts](<../../src/services/api-client.ts>) — URL (7), `request<T>` (268), `authTokenStore` (334), `apiClient.login` (341), `state` (359), workflow clients (420/436).
9. [backend/app/main.py](<../../backend/app/main.py>) — auth/workflow/sync router registrations (32/38/44).
10. [backend/app/schemas/api.py](<../../backend/app/schemas/api.py>) — `UserOut` (8), `LoginIn` (17), `TokenOut` (31).
11. [backend/app/api/auth.py](<../../backend/app/api/auth.py>) — auth prefix (18), `_normalize` (59), `login` (64).
12. [backend/app/db/session.py](<../../backend/app/db/session.py>) — engine/session factory (40–45), `get_db` (48); read only, do not import just to study.
13. [backend/app/core/config.py](<../../backend/app/core/config.py>) — public algorithm/lifetime defaults (14–15), settings declaration (80), URL normalization (99), `get_settings` (123). Do not copy secret values.
14. [backend/app/models/entities.py](<../../backend/app/models/entities.py>) — `UserRole` (33), `User` (69), `ClinicStaffMembership` (88).
15. [backend/app/core/security.py](<../../backend/app/core/security.py>) — hasher (11), `verify_password` (18), `create_access_token` (25), `decode_access_token` (38).
16. [src/services/token-storage.ts](<../../src/services/token-storage.ts>) — unified import's TypeScript fallback and platform-resolution comment.
17. [src/services/token-storage.native.ts](<../../src/services/token-storage.native.ts>) — native SecureStore implementation (6–10).
18. [src/services/token-storage.web.ts](<../../src/services/token-storage.web.ts>) — memory-only Web implementation (7–17).
19. [backend/app/api/sync.py](<../../backend/app/api/sync.py>) — `state` endpoint (13), called before frontend sign-in reports success.
20. [backend/app/api/deps.py](<../../backend/app/api/deps.py>) — `get_current_user` (15), `require_role` (31), `require_receptionist` (48), `get_staff_clinic_id` (52).
21. [backend/app/services/state.py](<../../backend/app/services/state.py>) — `build_state` (77), returned identity/role fields (130–136).
22. [src/types/index.ts](<../../src/types/index.ts>) — `UserRole` (1) and `CurrentUser` (57), used by frontend state.
23. [src/app/reception/_layout.tsx](<../../src/app/reception/_layout.tsx>) — `ReceptionLayout` (2).
24. [src/app/reception/(tabs)/_layout.tsx](<../../src/app/reception/(tabs)/_layout.tsx>) — `ReceptionTabsLayout` (6), index tab (22).
25. [src/app/reception/(tabs)/index.tsx](<../../src/app/reception/(tabs)/index.tsx>) — `ReceptionHomeScreen` (14), `load` (16), initial effect (17).
26. [backend/app/api/clinic_workflow.py](<../../backend/app/api/clinic_workflow.py>) — `_require_staff` (37), payload serializers (98/115), `list_visits` (216), `list_follow_ups` (302): the current dashboard's real data path.
27. [backend/app/api/reception.py](<../../backend/app/api/reception.py>) — `reception_home` signature (64), for comparison with the separate receptionist-only API; it is not called by the current dashboard load.
