// Minimal Cognito sign-in with no SDK: InitiateAuth with USER_PASSWORD_AUTH.
// Enable that flow on the app client (no client secret). Returns the access token
// that API Gateway's JWT authorizer validates.
import { ApiError } from "./errors";

const REGION = import.meta.env.VITE_COGNITO_REGION;
const CLIENT_ID = import.meta.env.VITE_COGNITO_CLIENT_ID;

export async function cognitoSignIn(username: string, password: string): Promise<string> {
  if (!REGION || !CLIENT_ID) throw new ApiError(500, { message: "Cognito is not configured (VITE_COGNITO_REGION, VITE_COGNITO_CLIENT_ID)." });
  const res = await fetch(`https://cognito-idp.${REGION}.amazonaws.com/`, {
    method: "POST",
    headers: {
      "Content-Type": "application/x-amz-json-1.1",
      "X-Amz-Target": "AWSCognitoIdentityProviderService.InitiateAuth",
    },
    body: JSON.stringify({
      AuthFlow: "USER_PASSWORD_AUTH",
      ClientId: CLIENT_ID,
      AuthParameters: { USERNAME: username, PASSWORD: password },
    }),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const msg = data?.__type?.includes("NotAuthorized") ? "Wrong username or password." : data?.message || "Sign-in failed.";
    throw new ApiError(401, { code: "AUTH", message: msg });
  }
  if (data.ChallengeName) {
    // Seeded demo users should be created with a permanent password (admin-set-user-password --permanent).
    throw new ApiError(401, { code: "AUTH_CHALLENGE", message: `This account needs ${data.ChallengeName}. Ask T1 to set a permanent password.` });
  }
  return data.AuthenticationResult.AccessToken as string;
}
