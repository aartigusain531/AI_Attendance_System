import React from 'react';
import { StyleSheet, Text, View } from 'react-native';
import AppButton from '../components/AppButton';
import { colors } from '../theme';

export default function RegisterScreen({ navigation }) {
  return (
    <View style={styles.container}>
      <View style={styles.card}>
        <View style={styles.icon}>
          <Text style={styles.iconText}>+</Text>
        </View>
        <Text style={styles.title}>Get started</Text>
        <Text style={styles.subtitle}>
          Your school administrator can help you set up an account and access
          the attendance workspace.
        </Text>
        <AppButton title="Back to Login" onPress={() => navigation.goBack()} />
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    justifyContent: 'center',
    padding: 24,
    backgroundColor: colors.background,
  },
  card: {
    padding: 26,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: 18,
    backgroundColor: colors.surface,
  },
  icon: {
    width: 46,
    height: 46,
    alignItems: 'center',
    justifyContent: 'center',
    marginBottom: 18,
    borderRadius: 14,
    backgroundColor: colors.blueSoft,
  },
  iconText: {
    color: colors.blue,
    fontSize: 26,
    fontWeight: '500',
  },
  title: {
    marginBottom: 8,
    color: colors.ink,
    fontSize: 25,
    fontWeight: '700',
  },
  subtitle: {
    marginBottom: 24,
    color: colors.muted,
    fontSize: 15,
    lineHeight: 23,
  },
});
