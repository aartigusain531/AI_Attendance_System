import React, { useEffect, useState, useRef } from 'react';
import { ScrollView, StyleSheet, Text, View } from 'react-native';
import { Camera, CameraType } from 'expo-camera';
import { useIsFocused } from '@react-navigation/native';
import AppButton from '../components/AppButton';
import { colors } from '../theme';

export default function PermissionsScreen() {
  const [hasCameraPermission, setHasCameraPermission] = useState(false);
  const [hasMicrophonePermission, setHasMicrophonePermission] = useState(false);
  const [permissionChecked, setPermissionChecked] = useState(false);
  const [cameraType, setCameraType] = useState(CameraType.back);
  const [cameraTypes, setCameraTypes] = useState([]);
  const isFocused = useIsFocused();
  const cameraRef = useRef(null);

  useEffect(() => {
    async function loadPermissions() {
      const { status: cameraStatus } = await Camera.getCameraPermissionsAsync();
      const { status: micStatus } = await Camera.getMicrophonePermissionsAsync();
      setHasCameraPermission(cameraStatus === 'granted');
      setHasMicrophonePermission(micStatus === 'granted');
      setPermissionChecked(true);
    }
    loadPermissions();

    Camera.getAvailableCameraTypesAsync()
      .then((types) => setCameraTypes(types || []))
      .catch(() => setCameraTypes([]));
  }, []);

  async function requestAllPermissions() {
    try {
      const cameraPermission = await Camera.requestCameraPermissionsAsync();
      const micPermission = await Camera.requestMicrophonePermissionsAsync();

      const cameraGranted = cameraPermission.status === 'granted';
      const micGranted = micPermission.status === 'granted';

      setHasCameraPermission(cameraGranted);
      setHasMicrophonePermission(micGranted);
      setPermissionChecked(true);

      if (!cameraGranted || !micGranted) {
        alert('Camera and microphone access are required for attendance verification.');
      }
    } catch (error) {
      console.error('Permission request failed:', error);
      setPermissionChecked(true);
    }
  }

  function toggleCameraType() {
    setCameraType((current) =>
      current === CameraType.back ? CameraType.front : CameraType.back
    );
  }

  return (
    <View style={styles.container}>
      <ScrollView contentContainerStyle={styles.content}>
        <Text style={styles.eyebrow}>ATTENDANCE SETUP</Text>
        <Text style={styles.title}>Camera & microphone</Text>
        <Text style={styles.subtitle}>
          Confirm device access and preview your camera before continuing.
        </Text>

        <View style={styles.statusCard}>
          <View style={styles.statusRow}>
            <Text style={styles.statusLabel}>Camera</Text>
            <View style={[
              styles.statusBadge,
              hasCameraPermission ? styles.grantedBadge : styles.pendingBadge,
            ]}>
              <Text style={[
                styles.statusValue,
                hasCameraPermission ? styles.grantedText : styles.pendingText,
              ]}>
                {hasCameraPermission ? 'Granted' : 'Not granted'}
              </Text>
            </View>
          </View>
          <View style={styles.divider} />
          <View style={styles.statusRow}>
            <Text style={styles.statusLabel}>Microphone</Text>
            <View style={[
              styles.statusBadge,
              hasMicrophonePermission ? styles.grantedBadge : styles.pendingBadge,
            ]}>
              <Text style={[
                styles.statusValue,
                hasMicrophonePermission ? styles.grantedText : styles.pendingText,
              ]}>
                {hasMicrophonePermission ? 'Granted' : 'Not granted'}
              </Text>
            </View>
          </View>
          <Text style={styles.cameraTypes}>
            Available cameras: {cameraTypes.join(', ') || 'Checking device'}
          </Text>
        </View>

        <AppButton
          title="Request Camera & Microphone Access"
          onPress={requestAllPermissions}
        />
        <View style={styles.buttonSpacing} />
        <AppButton
          title="Switch Camera"
          variant="secondary"
          onPress={toggleCameraType}
          disabled={!hasCameraPermission}
        />

        <Text style={styles.previewTitle}>Camera preview</Text>
        {permissionChecked && hasCameraPermission && isFocused ? (
          <View style={styles.previewContainer}>
            <Camera
              ref={cameraRef}
              style={styles.preview}
              type={cameraType}
              ratio="16:9"
            />
          </View>
        ) : (
          <View style={styles.previewPlaceholder}>
            <View style={styles.previewIcon}>
              <Text style={styles.previewIconText}>CAM</Text>
            </View>
            <Text style={styles.previewText}>
              Camera preview will appear here after access is granted.
            </Text>
          </View>
        )}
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
    padding: 20,
    paddingBottom: 32,
  },
  eyebrow: {
    marginBottom: 6,
    color: colors.teal,
    fontSize: 11,
    fontWeight: '700',
    letterSpacing: 1,
  },
  title: {
    marginBottom: 6,
    color: colors.ink,
    fontSize: 25,
    fontWeight: '700',
    letterSpacing: -0.3,
  },
  subtitle: {
    marginBottom: 18,
    color: colors.muted,
    fontSize: 14,
    lineHeight: 21,
  },
  statusCard: {
    marginBottom: 18,
    padding: 16,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: 13,
    backgroundColor: colors.surface,
  },
  statusRow: {
    minHeight: 36,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
  },
  statusLabel: {
    color: colors.ink,
    fontSize: 14,
    fontWeight: '600',
  },
  statusBadge: {
    paddingVertical: 5,
    paddingHorizontal: 9,
    borderRadius: 20,
  },
  grantedBadge: {
    backgroundColor: colors.greenSoft,
  },
  pendingBadge: {
    backgroundColor: '#F5F1E5',
  },
  statusValue: {
    fontSize: 11,
    fontWeight: '700',
  },
  grantedText: {
    color: colors.green,
  },
  pendingText: {
    color: '#786A3F',
  },
  divider: {
    height: 1,
    marginVertical: 6,
    backgroundColor: colors.border,
  },
  cameraTypes: {
    marginTop: 10,
    color: colors.muted,
    fontSize: 12,
  },
  buttonSpacing: {
    height: 10,
  },
  previewTitle: {
    marginTop: 24,
    marginBottom: 10,
    color: colors.ink,
    fontSize: 16,
    fontWeight: '700',
  },
  previewContainer: {
    height: 220,
    overflow: 'hidden',
    borderRadius: 14,
    backgroundColor: '#263D30',
  },
  preview: {
    flex: 1,
    width: '100%',
  },
  previewPlaceholder: {
    minHeight: 180,
    alignItems: 'center',
    justifyContent: 'center',
    padding: 22,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: 14,
    backgroundColor: colors.surface,
  },
  previewIcon: {
    width: 48,
    height: 48,
    alignItems: 'center',
    justifyContent: 'center',
    marginBottom: 12,
    borderRadius: 15,
    backgroundColor: colors.blueSoft,
  },
  previewIconText: {
    color: colors.blue,
    fontSize: 11,
    fontWeight: '800',
    letterSpacing: 0.4,
  },
  previewText: {
    maxWidth: 260,
    color: colors.muted,
    fontSize: 13,
    lineHeight: 20,
    textAlign: 'center',
  },
});
