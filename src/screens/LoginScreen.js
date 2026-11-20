import React from 'react';
import { ScrollView, StyleSheet, Text, View } from 'react-native';
import AppButton from '../components/AppButton';
import { colors } from '../theme';

export default function LoginScreen({ navigation }) {
  return (
    <View style={styles.container}>
      <ScrollView contentContainerStyle={styles.content}>
        <View style={styles.brand}>
          <View style={styles.brandMark}>
            <Text style={styles.brandMarkText}>AI</Text>
          </View>
          <Text style={styles.brandName}>AI Attendance</Text>
        </View>

        <View style={styles.card}>
          <Text style={styles.eyebrow}>SMARTER SCHOOL OPERATIONS</Text>
          <Text style={styles.title}>Attendance, made simple.</Text>
          <Text style={styles.subtitle}>
            Manage your attendance workspace with secure face and voice tools.
          </Text>
          <AppButton
            title="Go to Dashboard"
            onPress={() => navigation.replace('Dashboard')}
          />
          <View style={styles.buttonSpacing} />
          <AppButton
            title="Create account"
            variant="secondary"
            onPress={() => navigation.navigate('Register')}
          />
        </View>

        <Text style={styles.footer}>AI-powered attendance management</Text>
      </ScrollView>
    </View>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: colors.background,
  },
  content: {
    flexGrow: 1,
    justifyContent: 'center',
    padding: 24,
  },
  brand: {
    alignItems: 'center',
    marginBottom: 24,
  },
  brandMark: {
    width: 52,
    height: 52,
    alignItems: 'center',
    justifyContent: 'center',
    marginBottom: 12,
    borderRadius: 16,
    backgroundColor: colors.blue,
  },
  brandMarkText: {
    color: colors.surface,
    fontSize: 17,
    fontWeight: '800',
    letterSpacing: 1,
  },
  brandName: {
    color: colors.ink,
    fontSize: 18,
    fontWeight: '700',
  },
  card: {
    padding: 24,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: 18,
    backgroundColor: colors.surface,
    shadowColor: '#223453',
    shadowOffset: { width: 0, height: 12 },
    shadowOpacity: 0.08,
    shadowRadius: 24,
    elevation: 3,
  },
  eyebrow: {
    marginBottom: 10,
    color: colors.teal,
    fontSize: 11,
    fontWeight: '700',
    letterSpacing: 1.1,
  },
  title: {
    marginBottom: 10,
    color: colors.ink,
    fontSize: 28,
    fontWeight: '700',
    letterSpacing: -0.6,
  },
  subtitle: {
    marginBottom: 24,
    color: colors.muted,
    fontSize: 15,
    lineHeight: 23,
  },
  buttonSpacing: {
    height: 12,
  },
  footer: {
    marginTop: 22,
    color: colors.muted,
    fontSize: 12,
    textAlign: 'center',
  },
});
