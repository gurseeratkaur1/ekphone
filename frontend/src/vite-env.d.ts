/// <reference types="vite/client" />
interface ImportMetaEnv {
  readonly VITE_COGNITO_DOMAIN: string;
  readonly VITE_COGNITO_CLIENT_ID: string;
  readonly VITE_DEMO_OFFSET_SECONDS?: string;
}
