import { useEffect, useRef, useState } from "react";
import { Pressable, Text, TextInput, View } from "react-native";

import { accountKind } from "../core/api";
import { zh } from "../core/i18n";
import type { AppConfig, CodePurpose } from "../core/types";
import { styles } from "../ui/styles";

type Mode = "login" | "register" | "reset";

interface Props {
  busy: boolean;
  error: string;
  config: AppConfig | null;
  onLogin(account: string, password: string): void;
  onLoginWithCode(account: string, code: string): Promise<string>;
  // Each returns the text to show: an error, or "" when it worked.
  onSendCode(account: string, purpose: CodePurpose): Promise<{ error: string; resendAfter: number; channel?: string }>;
  onRegister(account: string, code: string, password: string): Promise<string>;
  onReset(account: string, code: string, password: string): Promise<string>;
  // "指纹登录" / "面容登录" with the account it logs in; null: no login key on this phone
  biometric: { label: string; account: string } | null;
  // ask for the fingerprint as soon as the screen shows (app start, not after a logout)
  biometricFirst: boolean;
  onBiometricLogin(): Promise<string>;
}

export function LoginScreen({
  busy, error, config, onLogin, onLoginWithCode, onSendCode, onRegister, onReset, biometric, biometricFirst,
  onBiometricLogin,
}: Props) {
  const [mode, setMode] = useState<Mode>("login");
  const [byCode, setByCode] = useState(false);
  const [account, setAccount] = useState("");
  const [password, setPassword] = useState("");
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
  const canCodeLogin = Boolean(config && (config.login_email || config.login_sms));
  const withCode = mode !== "login" || byCode;
  const switchTo = (next: Mode) => {
    setMode(next);
    setCode("");
    setPassword("");
    setMessage("");
    setFailure("");
  };

  const sendCode = async () => {
    setFailure("");
    setMessage("");
    const result = await onSendCode(account.trim(), mode === "login" ? "login" : mode);
    setWait(result.resendAfter);
    if (result.error) {
      setFailure(result.error);
    } else {
      setMessage(result.channel === "sms" ? zh.codeSentSms : zh.codeSentEmail);
    }
  };

  const submit = async () => {
    if (mode === "login" && !byCode) {
      onLogin(account.trim(), password);
      return;
    }
    setWorking(true);
    setFailure("");
    const result = mode === "login" ? await onLoginWithCode(account.trim(), code.trim())
      : await (mode === "register" ? onRegister : onReset)(account.trim(), code.trim(), password);
    setWorking(false);
    if (result) {
      setFailure(result);
    } else if (mode === "reset") {
      switchTo("login");
      setMessage(zh.resetDone);
    }
  };

  const shown = failure || (mode === "login" ? error : "");
  const pending = busy || working;
  const ready = account.trim() && (mode === "login" && byCode ? true : password.length >= (mode === "login" ? 1 : 6))
    && (!withCode || code.trim());
  const placeholder = !config || (config.register_email && config.register_sms) ? zh.accountField
    : config.register_sms ? zh.phone : zh.accountField;

  return (
    <View style={[styles.screen, { paddingHorizontal: 24, paddingTop: 100 }]}>
      <Text style={[styles.title, { flex: 0, fontSize: 26, marginBottom: 8 }]}>
        {mode === "login" ? zh.appName : mode === "register" ? zh.registerTitle : zh.resetTitle}
      </Text>
      <Text style={[styles.muted, { marginBottom: 24 }]}>
        {mode === "register" && config ? zh.trialOffer(config.trial_days) : " "}
      </Text>
      <TextInput
        style={styles.input}
        placeholder={placeholder}
        autoCapitalize="none"
        keyboardType={accountKind(account) === "email" ? "email-address" : "default"}
        autoComplete={mode === "login" ? "username" : "off"}
        value={account}
        onChangeText={setAccount}
      />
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
      {mode === "login" && byCode ? null : (
        <TextInput
          style={styles.input}
          placeholder={mode === "login" ? zh.password : zh.newPassword}
          secureTextEntry
          value={password}
          onChangeText={setPassword}
        />
      )}
      {shown ? <Text style={styles.error}>{shown}</Text> : null}
      {message && !shown ? <Text style={[styles.muted, { marginBottom: 12 }]}>{message}</Text> : null}
      <Pressable style={[styles.button, (pending || !ready) && { opacity: 0.6 }]} disabled={pending || !ready} onPress={submit}>
        <Text style={styles.buttonText}>
          {mode === "login" ? (pending ? zh.loggingIn : zh.login)
            : mode === "register" ? (pending ? zh.registering : zh.register) : zh.resetPassword}
        </Text>
      </Pressable>
      {mode === "login" && biometric ? (
        <Pressable
          style={[styles.button, styles.buttonOutline, { marginTop: 12 }, pending && { opacity: 0.6 }]}
          disabled={pending}
          onPress={biometricLogin}
        >
          <Text style={styles.buttonOutlineText}>{biometric.label}（{biometric.account}）</Text>
        </Pressable>
      ) : null}
      <View style={[styles.row, { justifyContent: "space-between", marginTop: 20 }]}>
        {mode === "login" ? (
          <>
            {canRegister ? (
              <Pressable onPress={() => switchTo("register")}><Text style={styles.link}>{zh.noAccount}</Text></Pressable>
            ) : <View />}
            {canCodeLogin ? (
              <Pressable onPress={() => { setByCode(!byCode); setFailure(""); setMessage(""); }}>
                <Text style={styles.link}>{byCode ? zh.passwordLogin : zh.codeLogin}</Text>
              </Pressable>
            ) : null}
            <Pressable onPress={() => switchTo("reset")}><Text style={styles.link}>{zh.forgotPassword}</Text></Pressable>
          </>
        ) : (
          <Pressable onPress={() => switchTo("login")}><Text style={styles.link}>‹ {zh.backToLogin}</Text></Pressable>
        )}
      </View>
    </View>
  );
}
