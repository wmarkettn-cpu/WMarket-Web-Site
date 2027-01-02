import { useAuth, useSignIn, useSignUp } from '@clerk/expo';
import { router, useLocalSearchParams, type Href } from 'expo-router';
import { useEffect, useRef, useState } from 'react';
import { Linking, Pressable, View } from 'react-native';
import { SITE } from '@/lib/config';
import { useColors } from '@/lib/theme';
import { Btn, Field, goBack, Page, s, T } from '@/ui/kit';

const MESSAGES: Record<string, string> = {
  form_identifier_not_found: 'Aucun compte avec cette adresse. Vérifie-la, ou crée un compte.',
  form_password_incorrect: 'Adresse ou mot de passe incorrect.',
  form_password_or_identifier_incorrect: 'Adresse ou mot de passe incorrect.',
  strategy_for_user_invalid: 'Ce compte n’a pas de mot de passe : demande un code par e-mail.',
  form_code_incorrect: 'Code incorrect. Vérifie l’e-mail reçu.',
  verification_expired: 'Ce code n’est plus valable : demande un nouveau code.',
  verification_failed: 'Trop d’essais : demande un nouveau code.',
  form_identifier_exists: 'Un compte existe déjà avec cette adresse : connecte-toi.',
  form_password_length_too_short: 'Le mot de passe doit contenir au moins 8 caractères.',
  form_password_pwned: 'Ce mot de passe est trop connu, choisis-en un autre.',
  form_param_format_invalid: 'Adresse e-mail invalide.',
  too_many_requests: 'Trop d’essais. Attends une minute puis réessaie.',
  user_locked: 'Compte bloqué pendant une heure après trop d’essais.',
  action_blocked: 'Nous n’avons pas pu vérifier ta connexion. Réessaie avec un autre réseau (Wi-Fi ou 4G).',
  native_api_disabled: 'La connexion n’est pas encore activée pour l’application.',
};
const explain = (e: unknown) => {
  const err = e as { code?: string; errors?: { code: string }[] } | null;
  return MESSAGES[err?.errors?.[0]?.code || ''] || MESSAGES[err?.code || ''] || 'Connexion impossible pour le moment. Vérifie ton réseau et réessaie.';
};
type Result = Promise<{ error: unknown }>;

export default function SignInScreen() {
  const c = useColors();
  const { suite } = useLocalSearchParams<{ suite?: string }>();
  const { isSignedIn } = useAuth();
  const { signIn } = useSignIn();
  const { signUp } = useSignUp();
  const [creating, setCreating] = useState(false);
  const [withPassword, setWithPassword] = useState(false);
  // What the code received by e-mail is for; empty = not asked yet
  const [step, setStep] = useState<'' | 'login' | 'device' | 'signup'>('');
  const [form, setForm] = useState({ email: '', password: '', first: '', last: '', code: '' });
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const left = useRef(false);
  const set = (k: keyof typeof form) => (v: string) => { setForm((f) => ({ ...f, [k]: v })); setError(''); };
  const email = form.email.trim().toLowerCase();

  // Signed in: back to where the client was going
  useEffect(() => {
    if (!isSignedIn || left.current) return;
    left.current = true;
    if (suite === '/commande') router.replace(suite as Href); else goBack();
  }, [isSignedIn, suite]);

  const run = async (work: () => Promise<void>) => {
    setBusy(true); setError('');
    try { await work(); } catch (e) { setError(typeof e === 'string' ? e : explain(e)); } finally { setBusy(false); }
  };
  const ok = async (r: Result) => { const { error: e } = await r; if (e) throw e; };
  const needEmail = () => { if (!/^\S+@\S+\.\S+$/.test(email)) throw 'Saisis ton adresse e-mail.'; };

  const sendCode = () => run(async () => { needEmail(); await ok(signIn.emailCode.sendCode({ emailAddress: email })); setStep('login'); });
  const login = () => run(async () => {
    needEmail();
    if (!form.password) throw 'Saisis ton mot de passe.';
    await ok(signIn.password({ emailAddress: email, password: form.password }));
    if (signIn.status === 'complete') await ok(signIn.finalize());
    // First sign-in on this phone: Clerk confirms it with a code
    else if (signIn.supportedSecondFactors?.some((f) => f.strategy === 'email_code')) { await ok(signIn.mfa.sendEmailCode()); setStep('device'); }
    else throw 'Connexion impossible avec ce mot de passe : demande un code par e-mail.';
  });
  const create = () => run(async () => {
    if (!form.first.trim() || !form.last.trim()) throw 'Saisis ton prénom et ton nom.';
    needEmail();
    if (form.password.length < 8) throw MESSAGES.form_password_length_too_short;
    await ok(signUp.password({ emailAddress: email, password: form.password, firstName: form.first.trim(), lastName: form.last.trim() }));
    await ok(signUp.verifications.sendEmailCode());
    setStep('signup');
  });
  const verify = () => run(async () => {
    const code = form.code.trim();
    if (code.length < 6) throw 'Saisis les 6 chiffres reçus par e-mail.';
    if (step === 'signup') {
      await ok(signUp.verifications.verifyEmailCode({ code }));
      if (signUp.status !== 'complete') throw 'Il manque des informations pour créer le compte. Recommence.';
      await ok(signUp.finalize());
      return;
    }
    await ok(step === 'device' ? signIn.mfa.verifyEmailCode({ code }) : signIn.emailCode.verifyCode({ code }));
    if (signIn.status !== 'complete') throw 'Connexion impossible avec ce code. Demande un nouveau code.';
    await ok(signIn.finalize());
  });
  const again = () => run(async () => {
    set('code')('');
    await ok(step === 'signup' ? signUp.verifications.sendEmailCode() : step === 'device' ? signIn.mfa.sendEmailCode() : signIn.emailCode.sendCode({ emailAddress: email }));
  });
  const restart = () => { setStep(''); setError(''); set('code')(''); signIn.reset(); signUp.reset(); };

  const problem = !!error && <View accessibilityRole="alert"><T color="danger">{error}</T></View>;
  const mail = <Field label="Adresse e-mail" value={form.email} onChangeText={set('email')} keyboardType="email-address" autoCapitalize="none" autoComplete="email" textContentType="emailAddress" autoCorrect={false} />;
  const pass = <Field label={creating ? 'Mot de passe (8 caractères minimum)' : 'Mot de passe'} value={form.password} onChangeText={set('password')} secureTextEntry autoCapitalize="none"
    autoComplete={creating ? 'new-password' : 'current-password'} textContentType={creating ? 'newPassword' : 'password'} />;

  if (step) return (
    <Page>
      <T kind="title">Saisis ton code</T>
      <T color="soft">Un code à 6 chiffres vient d’être envoyé à {email}. Regarde aussi dans les courriers indésirables.</T>
      <Field label="Code" value={form.code} onChangeText={(v) => set('code')(v.replace(/\D/g, ''))} keyboardType="number-pad" maxLength={6} autoFocus autoComplete="one-time-code" textContentType="oneTimeCode" style={{ fontSize: 24, letterSpacing: 8, textAlign: 'center' }} />
      {problem}
      <Btn title="Valider" onPress={verify} busy={busy} />
      <Btn kind="ghost" title="Recevoir un nouveau code" onPress={again} disabled={busy} />
      <Btn kind="ghost" title="Changer d’adresse" onPress={restart} disabled={busy} />
    </Page>
  );
  return (
    <Page>
      <View style={[s.row, { backgroundColor: c.surface2, borderRadius: 12, padding: 4 }]} accessibilityRole="tablist">
        {[['Se connecter', false], ['Créer un compte', true]].map(([label, value]) => (
          <Pressable key={String(label)} accessibilityRole="tab" accessibilityState={{ selected: creating === value }} onPress={() => { setCreating(!!value); setError(''); }}
            style={{ flex: 1, minHeight: 44, borderRadius: 9, alignItems: 'center', justifyContent: 'center', backgroundColor: creating === value ? c.bg : 'transparent' }}><T kind="bold" color={creating === value ? undefined : 'muted'}>{label}</T></Pressable>
        ))}
      </View>
      {creating ? <>
        <View style={{ flexDirection: 'row', gap: 12 }}>
          <View style={{ flex: 1 }}><Field label="Prénom" value={form.first} onChangeText={set('first')} autoComplete="given-name" textContentType="givenName" /></View>
          <View style={{ flex: 1 }}><Field label="Nom" value={form.last} onChangeText={set('last')} autoComplete="family-name" textContentType="familyName" /></View>
        </View>
        {mail}{pass}{problem}
        <View nativeID="clerk-captcha" />
        <Btn title="Créer mon compte" onPress={create} busy={busy} />
        <T kind="small" color="muted">En créant un compte, tu acceptes les conditions d’utilisation et la politique de confidentialité de WMARKET.</T>
        <View style={[s.row, { gap: 10 }]}>
          <Btn small kind="ghost" title="Conditions" onPress={() => { Linking.openURL(`${SITE}/conditions`); }} style={{ flex: 1 }} />
          <Btn small kind="ghost" title="Confidentialité" onPress={() => { Linking.openURL(`${SITE}/confidentialite`); }} style={{ flex: 1 }} />
        </View>
      </> : <>
        <T color="soft">Utilise le même compte que sur wmarket.tn. Si tu t’étais inscrit avec Google, saisis ton adresse Gmail et reçois un code.</T>
        {mail}{withPassword && pass}{problem}
        {withPassword ? <Btn title="Se connecter" onPress={login} busy={busy} /> : <Btn title="Recevoir un code par e-mail" onPress={sendCode} busy={busy} />}
        <Btn kind="ghost" title={withPassword ? 'Recevoir plutôt un code par e-mail' : 'Utiliser mon mot de passe'} onPress={() => { setWithPassword(!withPassword); setError(''); }} disabled={busy} />
      </>}
    </Page>
  );
}
