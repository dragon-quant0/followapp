import { Pressable, Text, View } from "react-native";

import { zh } from "../core/i18n";
import { styles } from "../ui/styles";

export function AboutScreen({ version, contact, onBack }: {
  version: string; contact: string; onBack(): void;
}) {
  return (
    <View style={styles.screen}>
      <View style={styles.header}>
        <Pressable onPress={onBack}>
          <Text style={styles.link}>‹ {zh.back}</Text>
        </Pressable>
        <Text style={[styles.title, { textAlign: "center" }]}>{zh.about}</Text>
        <View style={{ width: 48 }} />
      </View>
      <View style={styles.card}>
        <Text style={{ fontSize: 18, fontWeight: "600", marginBottom: 8 }}>{zh.appName}</Text>
        <Text style={[styles.value, { marginBottom: 8 }]}>{zh.aboutText}</Text>
        <Text style={[styles.muted, { marginBottom: 8 }]}>{zh.aboutData}</Text>
        {version ? <Text style={styles.muted}>{zh.aboutVersion}: {version}</Text> : null}
        {contact ? <Text style={[styles.muted, { marginTop: 4 }]}>{zh.contact}: {contact}</Text> : null}
      </View>
      <Text style={styles.disclaimer}>{zh.disclaimer}</Text>
    </View>
  );
}
