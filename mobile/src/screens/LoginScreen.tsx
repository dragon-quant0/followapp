import { useEffect, useRef, useState } from "react";
import { Pressable, ScrollView, Text, TextInput, View } from "react-native";

import { accountKind } from "../core/api";
import { MIN_PASSWORD } from "../core/constants";
import { zh } from "../core/i18n";
import type { AppConfig, CodePurpose } from "../core/types";
import { BandPicker } from "../ui/BandPicker";
import { colors, styles } from "../ui/styles";

// login: password or code (forgotten password: reset); a new member goes apply -> applied ->
// register (with the trial approval; without it straight to register), then logs in
type Mode = "login" | "apply" | "applied" | "register" | "reset";

interface Props {
  busy: boolean;
  // the last password login's failure (the session's)
  error: string;
  onClearError(): void;
  config: AppConfig | null;
  onLogin(account: string, password: string): void;
  onLoginWithCode(account: string, code: string): Promise<string>;
  // Each returns the text to show: an error, or "" when it worked.
  onSendCode(account: string, purpose: CodePurpose): Promise<{ error: string; resendAfter: number; channel?: string }>;
  // band: the capital band chosen (资金规模), when the screen asks for it
  onRegister(account: string, code: string, password: string, band?: string): Promise<string>;
  // an application for the trial (config.trial_approval): no code, the admin approves it
  onApply(account: string, name: string, note: string, band: string): Promise<string>;
  onReset(account: string, code: string, password: string): Promise<string>;
  // "指纹登录" / "面容登录" with the account it logs in; null: no login key on this phone
  biometric: { label: string; account: string } | null;
  // ask for the fingerprint as soon as the screen shows (app start, not after a logout)
  biometricFirst: boolean;
  onBiometricLogin(): Promise<string>;
}

// a step for a new member: what it is and the button that starts it
function Step({ title, text, action, testID, onPress }: {
  title: string; text: string; action: string; testID: string; onPress(): void;
}) {
  return (
    <View style={[styles.row, { marginBottom: 14 }]}>
      <View style={{ flex: 1, paddingRight: 12 }}>
        <Text style={{ fontSize: 15, fontWeight: "600", color: colors.text }}>{title}</Text>
        <Text style={[styles.muted, { marginTop: 2 }]}>{text}</Text>
      </View>
      <Pressable style={[styles.button, styles.buttonOutline, { paddingHorizontal: 14, paddingVertical: 8 }]}
        onPress={onPress} testID={testID}>
        <Text style={[styles.buttonOutlineText, { fontSize: 15 }]}>{action}</Text>
      </Pressable>
    </View>
  );
}

export function LoginScreen({
  busy, error, onClearError, config, onLogin, onLoginWithCode, onSendCode, onRegister, onApply, onReset,
  biometric, biometricFirst, onBiometricLogin,
}: Props) {
  const [mode, setMode] = useState<Mode>("login");
  const [byCode, setByCode] = useState(false);
  const [account, setAccount] = useState("");
  const [password, setPassword] = useState("");
  const [name, setName] = useState("");
  const [note, setNote] = useState("");
  const [band, setBand] = useState("");
  const [code, setCode] = useState("");
  const [message, setMessage] = useState("");
  const [failure, setFailure] = useState("");
  const [wait, setWait] = useState(0);
  const [working, setWorking] = useState(false);
  const asked = useRef(false);

  useEffect(() => {
    if (wait <= 0) {
      return undefined;
    }
    const timer = setTimeout(() => setWait(wait - 1), 1000);
    return () => clearTimeout(timer);
  }, [wait]);

  const biometricLogin = async () => {
    setWorking(true);
    setFailure("");
    setFailure(await onBiometricLogin());
    setWorking(false);
  };

  useEffect(() => {
    if (biometric && biometricFirst && !asked.current) {
      asked.current = true;
      void biometricLogin();
    }
    // once, when the login key is known
  }, [biometric, biometricFirst]);

  const canRegister = Boolean(config && (config.register_email || config.register_sms));
  const approval = Boolean(config?.trial_approval);
  const canCodeLogin = Boolean(config && (config.login_email || config.login_sms));
  const bands = config?.bands ?? [];
  // the capital band is chosen with the application, or at registration without one
  const asksBand = bands.length > 0 && (mode === "apply" || (mode === "register" && !approval));
  const withCode = mode === "register" || mode === "reset" || (mode === "login" && byCode);
  // the account typed stays from one mode to the next (applied -> register)
  const switchTo = (next: Mode) => {
    setMode(next);
    setCode("");
    setPassword("");
    setMessage("");
    setFailure("");
    onClearError();
  };
  const loginBy = (code: boolean) => {
    setByCode(code);
    setCode("");
    setFailure("");
    setMessage("");
    onClearError();
  };

  const sendCode = async () => {
    setFailure("");
    setMessage("");
    const result = await onSendCode(account.trim(), mode === "register" || mode === "reset" ? mode : "login");
    setWait(result.resendAfter);
    if (result.error) {
      setFailure(result.error);
    } else {
      setMessage(result.channel === "sms" ? zh.codeSentSms : zh.codeSentEmail);
    }
  };

  const submit = async () => {
    if (mode === "login" && !byCode) {
      setFailure("");
      onLogin(account.trim(), password);
      return;
    }
    setWorking(true);
    setFailure("");
    const result = mode === "apply" ? await onApply(account.trim(), name.trim(), note.trim(), band)
      : mode === "login" ? await onLoginWithCode(account.trim(), code.trim())
        : mode === "register" ? await onRegister(account.trim(), code.trim(), password, asksBand ? band : undefined)
          : await onReset(account.trim(), code.trim(), password);
    setWorking(false);
    if (result) {
      setFailure(result);
    } else if (mode === "apply") {
      switchTo("applied");
    } else if (mode === "reset") {
      switchTo("login");
      setMessage(zh.resetDone);
    }
  };

  const shown = failure || (mode === "login" && !byCode ? error : "");
  const pending = busy || working;
  const ready = Boolean(account.trim()) && (!withCode || Boolean(code.trim())) && (!asksBand || Boolean(band))
    && (mode === "apply" || (mode === "login" && byCode) || password.length >= (mode === "login" ? 1 : MIN_PASSWORD));
  // a new password still short: said under the field, not after the code is typed in vain
  const shortPassword = (mode === "register" || mode === "reset") && password.length > 0 && password.length < MIN_PASSWORD;
  const placeholder = !config || (config.register_email && config.register_sms) ? zh.accountField
    : config.register_sms ? zh.phone : zh.accountField;
  const title = { login: zh.appName, apply: zh.applyTrial, applied: zh.appliedTitle, register: zh.registerTitle,
    reset: zh.resetTitle }[mode];
  const intro = !config ? "" : mode === "apply" ? zh.applyIntro(config.trial_days)
    : mode === "register" ? (approval ? zh.registerHint(config.trial_days) : zh.trialOffer(config.trial_days)) : "";
  const action = mode === "login" ? (pending ? zh.loggingIn : zh.login)
    : mode === "apply" ? (pending ? zh.applying : zh.applySubmit)
      : mode === "register" ? (pending ? zh.registering : zh.register) : zh.resetPassword;

  if (mode === "applied") {
    return (
      <ScrollView style={styles.screen} contentContainerStyle={{ paddingHorizontal: 24, paddingTop: 72, paddingBottom: 40 }}>
        <Text style={[styles.title, { flex: 0, fontSize: 26, marginBottom: 12 }]}>{title}</Text>
        <Text style={[styles.value, { flex: 0, marginBottom: 24, lineHeight: 22 }]}>{zh.appliedText(account.trim())}</Text>
        <Pressable style={styles.button} onPress={() => switchTo("register")} testID="go-register">
          <Text style={styles.buttonText}>{zh.goRegister}</Text>
        </Pressable>
        <Pressable style={{ marginTop: 20 }} onPress={() => switchTo("login")}>
          <Text style={styles.link}>‹ {zh.backToLogin}</Text>
        </Pressable>
      </ScrollView>
    );
  }

  return (
    <ScrollView style={styles.screen} keyboardShouldPersistTaps="handled"
      contentContainerStyle={{ paddingHorizontal: 24, paddingTop: 72, paddingBottom: 40 }}>
      <Text style={[styles.title, { flex: 0, fontSize: 26, marginBottom: 8 }]}>{title}</Text>
      {intro ? <Text style={[styles.muted, { marginBottom: 20 }]}>{intro}</Text> : <View style={{ height: 12 }} />}
      {mode === "login" && canCodeLogin ? (
        <View style={[styles.row, { marginBottom: 16 }]}>
          <Pressable style={[styles.tab, !byCode && styles.tabActive]} onPress={() => loginBy(false)} testID="by-password">
            <Text style={[styles.tabText, !byCode && styles.tabTextActive]}>{zh.passwordLogin}</Text>
          </Pressable>
          <Pressable style={[styles.tab, byCode && styles.tabActive]} onPress={() => loginBy(true)} testID="by-code">
            <Text style={[styles.tabText, byCode && styles.tabTextActive]}>{zh.codeLogin}</Text>
          </Pressable>
        </View>
      ) : null}
      <TextInput
        style={styles.input}
        placeholder={placeholder}
        autoCapitalize="none"
        keyboardType={accountKind(account) === "email" ? "email-address" : "default"}
        autoComplete={mode === "login" ? "username" : "off"}
        value={account}
        onChangeText={setAccount}
      />
      {asksBand ? (
        <>
          <Text style={[styles.muted, { marginBottom: 6 }]}>{zh.bandPick}</Text>
          <BandPicker bands={bands} value={band} onChange={setBand} />
        </>
      ) : null}
      {withCode ? (
        <View style={[styles.row, { marginBottom: 12 }]}>
          <TextInput
            style={[styles.input, { flex: 1, marginBottom: 0, marginRight: 8 }]}
            placeholder={zh.code}
            keyboardType="number-pad"
            maxLength={6}
            value={code}
            onChangeText={setCode}
          />
          <Pressable
            style={[styles.button, { paddingHorizontal: 14 }, (wait > 0 || !account.trim()) && { opacity: 0.5 }]}
            disabled={wait > 0 || !account.trim()}
            onPress={sendCode}
          >
            <Text style={styles.buttonText}>{wait > 0 ? `${wait}${zh.resendIn}` : zh.sendCode}</Text>
          </Pressable>
        </View>
      ) : null}
      {mode === "apply" ? (
        <>
          <TextInput style={styles.input} placeholder={zh.applyName} maxLength={50} value={name} onChangeText={setName} />
          <TextInput style={[styles.input, { minHeight: 64 }]} placeholder={zh.applyNote} maxLength={500} multiline
            value={note} onChangeText={setNote} />
        </>
      ) : (mode === "login" && byCode) ? null : (
        <TextInput
          style={styles.input}
          placeholder={mode === "login" ? zh.password : zh.newPassword}
          secureTextEntry
          value={password}
          onChangeText={setPassword}
        />
      )}
      {shortPassword ? <Text style={[styles.muted, { marginTop: -4, marginBottom: 8 }]}>{zh.passwordShort}</Text> : null}
      {shown ? <Text style={styles.error}>{shown}</Text> : null}
      {message && !shown ? <Text style={[styles.muted, { marginBottom: 12 }]}>{message}</Text> : null}
      <Pressable style={[styles.button, (pending || !ready) && { opacity: 0.6 }]} disabled={pending || !ready} onPress={submit}>
        <Text style={styles.buttonText}>{action}</Text>
      </Pressable>
      {mode === "login" && !byCode ? (
        <Pressable style={{ alignSelf: "flex-end", marginTop: 12 }} onPress={() => switchTo("reset")}>
          <Text style={styles.link}>{zh.forgotPassword}</Text>
        </Pressable>
      ) : null}
      {mode === "login" && biometric ? (
        <Pressable
          style={[styles.button, styles.buttonOutline, { marginTop: 12 }, pending && { opacity: 0.6 }]}
          disabled={pending}
          onPress={biometricLogin}
        >
          <Text style={styles.buttonOutlineText}>{biometric.label}（{biometric.account}）</Text>
        </Pressable>
      ) : null}
      {mode === "login" && canRegister ? (
        <View style={{ marginTop: 32, paddingTop: 20, borderTopWidth: 1, borderTopColor: colors.border }}>
          <Text style={[styles.muted, { marginBottom: 14 }]}>{zh.newUser}</Text>
          {approval ? (
            <>
              <Step title={zh.stepApply} text={zh.stepApplyText} action={zh.applyTrial} testID="apply"
                onPress={() => switchTo("apply")} />
              <Step title={zh.stepRegister} text={zh.stepRegisterText} action={zh.register} testID="approved-register"
                onPress={() => switchTo("register")} />
              <Text style={styles.muted}>{zh.stepLogin}</Text>
            </>
          ) : (
            <Step title={zh.registerOpen} text={config ? zh.trialOffer(config.trial_days) : ""} action={zh.register}
              testID="approved-register" onPress={() => switchTo("register")} />
          )}
        </View>
      ) : null}
      {mode !== "login" ? (
        <Pressable style={{ marginTop: 20 }} onPress={() => switchTo("login")}>
          <Text style={styles.link}>‹ {zh.backToLogin}</Text>
        </Pressable>
      ) : null}
    </ScrollView>
  );
}
