import { useEffect, useState } from "react";
import { Modal, Pressable, Text, TextInput, View } from "react-native";

import { PICK_DEFAULT_POSITION } from "../core/constants";
import { zh } from "../core/i18n";
import { colors, styles } from "./styles";

// Asks for a pick's position (% of the account); empty is the default. A Modal works
// the same on Android, iOS, HarmonyOS and the web.
export function PositionDialog({ open, editing, initial, error, onAnswer, onDismiss }: {
  open: boolean; editing: boolean; initial: string; error: string;
  onAnswer(text: string): void; onDismiss(): void;
}) {
  const [text, setText] = useState(initial);
  useEffect(() => setText(initial), [initial, open]);
  return (
    <Modal visible={open} transparent animationType="fade" onRequestClose={onDismiss}>
      <View style={{ flex: 1, backgroundColor: "rgba(0,0,0,0.35)", justifyContent: "center", padding: 32 }}>
        <View style={[styles.card, { margin: 0 }]}>
          <Text style={[styles.value, { fontWeight: "600", marginBottom: 8 }]}>
            {editing ? zh.pickDialogEditTitle : zh.pickDialogTitle}
          </Text>
          <Text style={[styles.muted, { marginBottom: 10 }]}>{zh.pickDialogText(PICK_DEFAULT_POSITION)}</Text>
          <TextInput style={styles.input} value={text} onChangeText={setText} keyboardType="decimal-pad"
            placeholder={String(PICK_DEFAULT_POSITION)} autoFocus testID="pick-position" />
          {error ? <Text style={styles.error}>{error}</Text> : null}
          <View style={[styles.row, { justifyContent: "flex-end", gap: 24, marginTop: 4 }]}>
            <Pressable hitSlop={10} onPress={onDismiss}>
              <Text style={[styles.link, { color: colors.muted }]}>{zh.cancel}</Text>
            </Pressable>
            <Pressable hitSlop={10} onPress={() => onAnswer(text)} testID="pick-confirm">
              <Text style={styles.link}>{zh.confirm}</Text>
            </Pressable>
          </View>
        </View>
      </View>
    </Modal>
  );
}
