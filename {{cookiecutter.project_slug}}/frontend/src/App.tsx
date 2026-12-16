import { HomePage } from "./components/pages/HomePage";
{%- if cookiecutter.auth == "password" %}
{%- if cookiecutter.use_claveunica == "yes" %}
import { ClaveUnicaButton } from "./components/molecules/ClaveUnicaButton";
{%- endif %}
{%- if cookiecutter.use_entra == "yes" %}
import { EntraButton } from "./components/molecules/EntraButton";
{%- endif %}
{%- if cookiecutter.use_google == "yes" %}
import { GoogleButton } from "./components/molecules/GoogleButton";
{%- endif %}
import { UserMenu } from "./components/molecules/UserMenu";
import { LoginPage } from "./components/pages/LoginPage";
import { RequireAuth } from "./components/organisms/RequireAuth";
import { AuthProvider } from "./lib/AuthContext";

// Everything behind the guard needs a session; the buttons below only appear when this
// project was generated with that provider AND its client id is set on the server.
export function App() {
  const providers = (
    <>
{%- if cookiecutter.use_entra == "yes" %}
      <EntraButton />
{%- endif %}
{%- if cookiecutter.use_google == "yes" %}
      <GoogleButton />
{%- endif %}
{%- if cookiecutter.use_claveunica == "yes" %}
      <ClaveUnicaButton />
{%- endif %}
    </>
  );
  return (
    <AuthProvider>
      <RequireAuth fallback={<LoginPage providers={providers} />}>
        <UserMenu />
        <HomePage />
      </RequireAuth>
    </AuthProvider>
  );
}
{%- else %}

export function App() {
  return <HomePage />;
}
{%- endif %}
