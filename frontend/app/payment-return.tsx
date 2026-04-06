import React, { useEffect, useState } from 'react';
import { ActivityIndicator, StyleSheet, Text, TouchableOpacity, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useLocalSearchParams, useRouter } from 'expo-router';
import { C } from '../src/utils/colors';
import { api } from '../src/utils/api';
import { useAuth } from '../src/context/AuthContext';

export default function PaymentReturn() {
  const router = useRouter();
  const { refreshUser } = useAuth();
  const params = useLocalSearchParams<{
    session_id?: string;
    razorpay_payment_id?: string;
    razorpay_payment_link_id?: string;
    razorpay_payment_link_reference_id?: string;
    razorpay_payment_link_status?: string;
    razorpay_signature?: string;
  }>();
  const [loading, setLoading] = useState(true);
  const [status, setStatus] = useState<'paid' | 'pending' | 'error'>('pending');
  const [message, setMessage] = useState('Verifying your Razorpay payment...');

  useEffect(() => {
    const verify = async () => {
      if (
        !params.session_id ||
        !params.razorpay_payment_id ||
        !params.razorpay_payment_link_id ||
        !params.razorpay_payment_link_reference_id ||
        !params.razorpay_payment_link_status ||
        !params.razorpay_signature
      ) {
        setStatus('error');
        setMessage('The Razorpay return URL is missing payment details. Open the member plans screen and check the payment status there.');
        setLoading(false);
        return;
      }

      try {
        const result = await api.post('/api/member/razorpay/verify-return', {
          session_id: params.session_id,
          razorpay_payment_id: params.razorpay_payment_id,
          razorpay_payment_link_id: params.razorpay_payment_link_id,
          razorpay_payment_link_reference_id: params.razorpay_payment_link_reference_id,
          razorpay_payment_link_status: params.razorpay_payment_link_status,
          razorpay_signature: params.razorpay_signature,
        });
        if (result.status === 'paid') {
          await refreshUser();
          setStatus('paid');
          setMessage(`Payment confirmed. Reference: ${result.payment_id || result.reference_id}`);
        } else {
          setStatus('pending');
          setMessage('Razorpay has not marked this payment as paid yet. Go back to Plans and tap Check Status.');
        }
      } catch (error: any) {
        setStatus('error');
        setMessage(error?.message || 'Could not verify the payment with the backend.');
      } finally {
        setLoading(false);
      }
    };

    verify();
  }, [
    params.razorpay_payment_id,
    params.razorpay_payment_link_id,
    params.razorpay_payment_link_reference_id,
    params.razorpay_payment_link_status,
    params.razorpay_signature,
    params.session_id,
    refreshUser,
  ]);

  return (
    <SafeAreaView style={styles.container}>
      <View style={styles.card}>
        {loading ? <ActivityIndicator size="large" color={C.primary} /> : null}
        <Text style={styles.title}>
          {loading ? 'Checking Payment' : status === 'paid' ? 'Payment Confirmed' : status === 'pending' ? 'Payment Pending' : 'Payment Error'}
        </Text>
        <Text style={styles.message}>{message}</Text>
        <TouchableOpacity style={styles.primaryBtn} onPress={() => router.replace('/(member)/plans')}>
          <Text style={styles.primaryText}>Go to Membership Plans</Text>
        </TouchableOpacity>
        <TouchableOpacity style={styles.secondaryBtn} onPress={() => router.replace('/(member)')}>
          <Text style={styles.secondaryText}>Go to Home</Text>
        </TouchableOpacity>
      </View>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: C.bg, justifyContent: 'center', padding: 20 },
  card: {
    backgroundColor: C.surface,
    borderRadius: 16,
    borderWidth: 1,
    borderColor: C.border,
    padding: 20,
    alignItems: 'center',
  },
  title: { color: C.text, fontSize: 22, fontWeight: '800', marginTop: 16, textAlign: 'center' },
  message: { color: C.textSec, fontSize: 14, lineHeight: 21, textAlign: 'center', marginTop: 10 },
  primaryBtn: {
    width: '100%',
    backgroundColor: C.primary,
    borderRadius: 10,
    alignItems: 'center',
    justifyContent: 'center',
    paddingVertical: 14,
    marginTop: 20,
  },
  primaryText: { color: '#FFF', fontSize: 14, fontWeight: '700', letterSpacing: 0.5 },
  secondaryBtn: {
    width: '100%',
    borderRadius: 10,
    alignItems: 'center',
    justifyContent: 'center',
    paddingVertical: 12,
    marginTop: 10,
    borderWidth: 1,
    borderColor: C.border,
    backgroundColor: C.elevated,
  },
  secondaryText: { color: C.textSec, fontSize: 13, fontWeight: '600' },
});
