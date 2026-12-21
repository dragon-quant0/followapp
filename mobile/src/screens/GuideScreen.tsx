import { Linking, Pressable, ScrollView, Text, View } from "react-native";

import { zh } from "../core/i18n";
import { styles } from "../ui/styles";

// How to keep the Android app receiving in the background: the phone's settings that
// stop it from being cleaned up (written for Xiaomi's HyperOS, the others in a line).
export function GuideScreen({ onBack }: { onBack(): void }) {
  return (
    <View style={styles.screen}>
      <View style={styles.header}>
        <Pressable onPress={onBack}>
          <Text style={styles.link}>‹ {zh.back}</Text>
        </Pressable>
        <Text style={[styles.title, { textAlign: "center" }]}>{zh.guideTitle}</Text>
        <View style={{ width: 48 }} />
      </View>
      <ScrollView>
        <View style={styles.card}>
          <Text style={styles.value}>{zh.guideIntro}</Text>
          <Pressable style={[styles.button, { marginTop: 12 }]} onPress={() => void Linking.openSettings()}
            testID="guide-settings">
            <Text style={styles.buttonText}>{zh.guideSettings}</Text>
          </Pressable>
        </View>
        <View style={styles.card}>
          {zh.guideSteps.map((step, index) => (
            <View key={index} style={[styles.row, { alignItems: "flex-start", marginBottom: 10 }]}>
              <Text style={[styles.value, { flex: 0, width: 24, fontWeight: "600" }]}>{index + 1}</Text>
              <Text style={styles.value}>{step}</Text>
            </View>
          ))}
        </View>
        <Text style={[styles.muted, { marginHorizontal: 16, marginTop: 6 }]}>{zh.guideOther}</Text>
        <Text style={[styles.muted, { marginHorizontal: 16, marginTop: 6, marginBottom: 24 }]}>{zh.guideBattery}</Text>
      </ScrollView>
    </View>
  );
}
