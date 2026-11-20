import React from 'react';
import { ScrollView, StyleSheet, Text, View } from 'react-native';
import AppButton from '../components/AppButton';
import { colors } from '../theme';

export default function DashboardScreen({ navigation }) {
  return (
    <View style={styles.container}>
      <ScrollView contentContainerStyle={styles.content}>
        <Text style={styles.eyebrow}>OVERVIEW</Text>
        <Text style={styles.title}>Welcome back</Text>
        <Text style={styles.subtitle}>
          Your attendance workspace is ready.
        </Text>

        <View style={styles.statusCard}>
          <View style={styles.statusDot} />
          <View style={styles.statusCopy}>
            <Text style={styles.statusTitle}>System status</Text>
            <Text style={styles.statusText}>All services are ready</Text>
          </View>
          <Text style={styles.ready}>READY</Text>
        </View>

        <Text style={styles.sectionTitle}>Quick actions</Text>
        <View style={styles.actionCard}>
          <View style={styles.actionIcon}>
            <Text style={styles.actionIconText}>01</Text>
          </View>
          <Text style={styles.actionTitle}>Take attendance</Text>
          <Text style={styles.actionDescription}>
            Open the attendance workspace and continue to device setup.
          </Text>
          <AppButton
            title="Open Attendance"
            onPress={() => navigation.navigate('Attendance')}
          />
        </View>

        <View style={styles.actionCard}>
          <View style={styles.actionIcon}>
            <Text style={styles.actionIconText}>02</Text>
          </View>
          <Text style={styles.actionTitle}>Device permissions</Text>
          <Text style={styles.actionDescription}>
            Check camera and microphone access before getting started.
          </Text>
          <AppButton
            title="Check Camera & Microphone"
            variant="secondary"
            onPress={() => navigation.navigate('Permissions')}
          />
        </View>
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
    padding: 22,
    paddingBottom: 36,
  },
  eyebrow: {
    marginBottom: 6,
    color: colors.teal,
    fontSize: 11,
    fontWeight: '700',
    letterSpacing: 1,
  },
  title: {
    color: colors.ink,
    fontSize: 29,
    fontWeight: '700',
    letterSpacing: -0.5,
  },
  subtitle: {
    marginTop: 6,
    marginBottom: 22,
    color: colors.muted,
    fontSize: 15,
  },
  statusCard: {
    flexDirection: 'row',
    alignItems: 'center',
    padding: 16,
    borderWidth: 1,
    borderColor: '#D4E3D0',
    borderRadius: 13,
    backgroundColor: colors.greenSoft,
  },
  statusDot: {
    width: 10,
    height: 10,
    marginRight: 12,
    borderRadius: 5,
    backgroundColor: '#5D8A5E',
  },
  statusCopy: {
    flex: 1,
  },
  statusTitle: {
    color: colors.ink,
    fontSize: 14,
    fontWeight: '700',
  },
  statusText: {
    marginTop: 2,
    color: colors.muted,
    fontSize: 12,
  },
  ready: {
    color: colors.green,
    fontSize: 11,
    fontWeight: '800',
    letterSpacing: 0.6,
  },
  sectionTitle: {
    marginTop: 26,
    marginBottom: 12,
    color: colors.ink,
    fontSize: 17,
    fontWeight: '700',
  },
  actionCard: {
    marginBottom: 14,
    padding: 18,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: 14,
    backgroundColor: colors.surface,
  },
  actionIcon: {
    width: 38,
    height: 38,
    alignItems: 'center',
    justifyContent: 'center',
    marginBottom: 14,
    borderRadius: 11,
    backgroundColor: colors.blueSoft,
  },
  actionIconText: {
    color: colors.blue,
    fontSize: 12,
    fontWeight: '800',
  },
  actionTitle: {
    marginBottom: 5,
    color: colors.ink,
    fontSize: 16,
    fontWeight: '700',
  },
  actionDescription: {
    marginBottom: 16,
    color: colors.muted,
    fontSize: 13,
    lineHeight: 20,
  },
});
