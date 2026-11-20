import React from 'react';
import { StyleSheet, Text, View } from 'react-native';
import AppButton from '../components/AppButton';
import { colors } from '../theme';

export default function AttendanceScreen({ navigation }) {
  return (
    <View style={styles.container}>
      <View style={styles.card}>
        <View style={styles.icon}>
          <Text style={styles.iconText}>01</Text>
        </View>
        <Text style={styles.title}>Attendance</Text>
        <Text style={styles.subtitle}>
          Prepare your device for face and voice attendance verification.
        </Text>
        <AppButton
          title="Set Up Camera & Microphone"
          onPress={() => navigation.navigate('Permissions')}
        />
        <View style={styles.buttonSpacing} />
        <AppButton
          title="Back to Dashboard"
          variant="secondary"
          onPress={() => navigation.goBack()}
        />
      </View>
      <Text style={styles.note}>
        Camera and microphone access can be reviewed before attendance begins.
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    justifyContent: 'center',
    padding: 22,
    backgroundColor: colors.background,
  },
  card: {
    padding: 24,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: 16,
    backgroundColor: colors.surface,
  },
  icon: {
    width: 42,
    height: 42,
    alignItems: 'center',
    justifyContent: 'center',
    marginBottom: 16,
    borderRadius: 12,
    backgroundColor: colors.blueSoft,
  },
  iconText: {
    color: colors.blue,
    fontSize: 12,
    fontWeight: '800',
  },
  title: {
    marginBottom: 8,
    color: colors.ink,
    fontSize: 26,
    fontWeight: '700',
  },
  subtitle: {
    marginBottom: 22,
    color: colors.muted,
    fontSize: 15,
    lineHeight: 23,
  },
  buttonSpacing: {
    height: 12,
  },
  note: {
    marginTop: 16,
    color: colors.muted,
    fontSize: 12,
    lineHeight: 18,
    textAlign: 'center',
  },
});
