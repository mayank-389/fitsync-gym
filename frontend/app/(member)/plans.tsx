import React, { useEffect, useState } from 'react';
import { View, Text, StyleSheet, ScrollView, TouchableOpacity, Alert, ActivityIndicator, Modal, Platform, Linking } from 'react-native';
import { useAuth } from '../../src/context/AuthContext';
import { SafeAreaView } from 'react-native-safe-area-context';
import { Ionicons } from '@expo/vector-icons';
import { C } from '../../src/utils/colors';
import { api } from '../../src/utils/api';
import { Card, EmptyState, LoadingScreen } from '../../src/components/ui';

const formatDuration = (days: number) => {
  if (days === 30) return 'Monthly - 30 days';
  if (days === 90) return 'Quarterly - 90 days';
  if (days === 180) return 'Half-Yearly - 180 days';
  if (days === 365) return 'Yearly - 365 days';
  return `${days} days`;
};

const PAYMENT_OPTIONS = [
  { id: 'card', title: 'Card', subtitle: 'Prefer card in the Razorpay payment page' },
  { id: 'upi', title: 'UPI', subtitle: 'Prefer UPI or scan-and-pay in Razorpay' },
  { id: 'qr', title: 'QR', subtitle: 'Prefer QR-style UPI payment in Razorpay' },
];

export default function MemberPlans() {
  const { user, refreshUser } = useAuth();
  const [plans, setPlans] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [purchasing, setPurchasing] = useState<string | null>(null);
  const [gatewayVisible, setGatewayVisible] = useState(false);
  const [selectedPlan, setSelectedPlan] = useState<any | null>(null);
  const [selectedMethod, setSelectedMethod] = useState<'card' | 'upi' | 'qr'>('card');
  const [cashCodes, setCashCodes] = useState<Record<string, string>>({});
  const [pendingPayments, setPendingPayments] = useState<Record<string, any>>({});

  useEffect(() => {
    if (!user?.gym_id) return;
    api.get(`/api/gyms/${user.gym_id}/plans`).then(setPlans).catch(console.error).finally(() => setLoading(false));
  }, [user?.gym_id]);

  const openGatewayPicker = (plan: any) => {
    setSelectedPlan(plan);
    setSelectedMethod('card');
    setGatewayVisible(true);
  };

  const openPaymentUrl = async (target: string) => {
    if (!target) return;
    if (Platform.OS === 'web' && typeof window !== 'undefined') {
      window.location.assign(target);
      return;
    }
    await Linking.openURL(target);
  };

  const handlePurchase = async () => {
    if (!selectedPlan) return;
    setPurchasing(selectedPlan.plan_id);
    try {
      const res = await api.post('/api/member/razorpay/payment-links', { plan_id: selectedPlan.plan_id, method: selectedMethod });
      setPendingPayments(prev => ({ ...prev, [selectedPlan.plan_id]: res }));
      setGatewayVisible(false);
      await openPaymentUrl(res.short_url);
      Alert.alert(
        'Razorpay opened',
        `Complete payment for ${selectedPlan.plan_name} in the Razorpay page. If the plan does not activate automatically when you return, tap Check Status.`,
      );
    } catch (e: any) {
      Alert.alert('Error', e.message);
    } finally {
      setPurchasing(null);
    }
  };

  const handleCheckPaymentStatus = async (plan: any) => {
    const session = pendingPayments[plan.plan_id];
    if (!session?.session_id) return;
    setPurchasing(plan.plan_id);
    try {
      const res = await api.get(`/api/member/razorpay/payment-links/${session.session_id}`);
      setPendingPayments(prev => ({ ...prev, [plan.plan_id]: res }));
      if (res.status === 'paid') {
        await refreshUser();
        Alert.alert('Payment confirmed', `${plan.plan_name} is now active.\nReference: ${res.payment_id || res.reference_id}`);
      } else {
        Alert.alert('Still pending', 'Razorpay has not marked this payment as paid yet. Finish the payment page and try again.');
      }
    } catch (e: any) {
      Alert.alert('Error', e.message);
    } finally {
      setPurchasing(null);
    }
  };

  const handleCashRequest = async (plan: any) => {
    try {
      const res = await api.post(`/api/gyms/${user?.gym_id}/cash-requests`, { plan_id: plan.plan_id });
      setCashCodes(prev => ({ ...prev, [plan.plan_id]: res.cash_code }));
      Alert.alert('Cash request created', `Show this code to the gym owner for ${plan.plan_name}: ${res.cash_code}`);
    } catch (e: any) {
      Alert.alert('Error', e.message);
    }
  };

  if (loading) return <LoadingScreen />;

  return (
    <SafeAreaView style={styles.container}>
      <ScrollView contentContainerStyle={styles.scroll}>
        <Text style={styles.title}>MEMBERSHIP PLANS</Text>
        <Text style={styles.subtitle}>Choose a plan that fits your goals</Text>
        {plans.length === 0 ? (
          <EmptyState
            icon="albums-outline"
            title="No plans available yet"
            subtitle="Ask your gym owner to publish membership plans for this gym."
          />
        ) : (
          plans.map((plan, i) => {
            const popular = i === 1;
            return (
              <Card key={plan.plan_id} style={popular ? styles.popularCard : {}}>
                {popular && (
                  <View style={styles.popularBadge}>
                    <Text style={styles.popularText}>MOST POPULAR</Text>
                  </View>
                )}
                <Text style={styles.planName}>{plan.plan_name}</Text>
                <View style={styles.priceRow}>
                  <Text style={styles.price}>Rs {Number(plan.price).toLocaleString('en-IN')}</Text>
                  <Text style={styles.duration}>{formatDuration(plan.duration_days)}</Text>
                </View>
                <View style={styles.features}>
                  <View style={styles.featureRow}>
                    <Ionicons name="checkmark" size={14} color={C.success} />
                    <Text style={styles.featureText}>Full gym access</Text>
                  </View>
                  <View style={styles.featureRow}>
                    <Ionicons name="checkmark" size={14} color={C.success} />
                    <Text style={styles.featureText}>Attendance tracking</Text>
                  </View>
                  {plan.duration_days >= 90 && (
                    <View style={styles.featureRow}>
                      <Ionicons name="checkmark" size={14} color={C.success} />
                      <Text style={styles.featureText}>Priority support</Text>
                    </View>
                  )}
                  {plan.duration_days >= 365 && (
                    <View style={styles.featureRow}>
                      <Ionicons name="checkmark" size={14} color={C.success} />
                      <Text style={styles.featureText}>Personal trainer session</Text>
                    </View>
                  )}
                </View>
                <TouchableOpacity
                  testID={`buy-plan-${plan.plan_id}`}
                  style={[styles.buyBtn, popular && styles.buyBtnPopular]}
                  onPress={() => openGatewayPicker(plan)}
                  disabled={purchasing === plan.plan_id}
                >
                  {purchasing === plan.plan_id ? (
                    <ActivityIndicator color="#FFF" />
                  ) : (
                    <Text style={styles.buyText}>ACTIVATE NOW</Text>
                  )}
                </TouchableOpacity>
                <TouchableOpacity
                  testID={`cash-plan-${plan.plan_id}`}
                  style={styles.cashBtn}
                  onPress={() => handleCashRequest(plan)}
                >
                  <Ionicons name="cash-outline" size={16} color={C.textSec} />
                  <Text style={styles.cashText}>Pay with Cash</Text>
                </TouchableOpacity>
                {cashCodes[plan.plan_id] ? (
                  <View style={styles.cashCodeBox}>
                    <Text style={styles.cashCodeLabel}>Cash Code</Text>
                    <Text style={styles.cashCodeValue}>{cashCodes[plan.plan_id]}</Text>
                    <Text style={styles.cashCodeHint}>Share this 6-character code with the owner while paying cash.</Text>
                  </View>
                ) : null}
                {pendingPayments[plan.plan_id] ? (
                  <View style={styles.pendingBox}>
                    <Text style={styles.pendingLabel}>Razorpay Session</Text>
                    <Text style={styles.pendingValue}>
                      Status: {String(pendingPayments[plan.plan_id].status || 'created').toUpperCase()}
                    </Text>
                    <Text style={styles.pendingHint}>
                      Reference: {pendingPayments[plan.plan_id].reference_id}
                    </Text>
                    <View style={styles.pendingActions}>
                      <TouchableOpacity
                        style={styles.pendingActionBtn}
                        onPress={() => {
                          const target = pendingPayments[plan.plan_id]?.short_url;
                          if (target) {
                            openPaymentUrl(target);
                          }
                        }}
                      >
                        <Text style={styles.pendingActionText}>Open Payment Page</Text>
                      </TouchableOpacity>
                      <TouchableOpacity
                        style={[styles.pendingActionBtn, styles.pendingActionBtnSecondary]}
                        onPress={() => handleCheckPaymentStatus(plan)}
                        disabled={purchasing === plan.plan_id}
                      >
                        {purchasing === plan.plan_id ? (
                          <ActivityIndicator color={C.text} />
                        ) : (
                          <Text style={[styles.pendingActionText, styles.pendingActionTextSecondary]}>Check Status</Text>
                        )}
                      </TouchableOpacity>
                    </View>
                  </View>
                ) : null}
              </Card>
            );
          })
        )}
      </ScrollView>
      <Modal visible={gatewayVisible} transparent animationType="fade" onRequestClose={() => setGatewayVisible(false)}>
        <View style={styles.modalBackdrop}>
          <View style={styles.modalCard}>
            <Text style={styles.modalTitle}>Choose Payment Gateway</Text>
            {selectedPlan ? (
              <Text style={styles.modalSubtitle}>{selectedPlan.plan_name} - Rs {Number(selectedPlan.price).toLocaleString('en-IN')}</Text>
            ) : null}
            <View style={styles.gatewayList}>
              {PAYMENT_OPTIONS.map(option => (
                <TouchableOpacity
                  key={option.id}
                  style={[styles.gatewayOption, selectedMethod === option.id && styles.gatewayOptionActive]}
                  onPress={() => setSelectedMethod(option.id as 'card' | 'upi' | 'qr')}
                >
                  <View style={styles.gatewayCopy}>
                    <Text style={[styles.gatewayTitle, selectedMethod === option.id && styles.gatewayTitleActive]}>{option.title}</Text>
                    <Text style={styles.gatewaySubtitle}>{option.subtitle}</Text>
                  </View>
                  {selectedMethod === option.id ? <Ionicons name="checkmark-circle" size={20} color={C.primary} /> : null}
                </TouchableOpacity>
              ))}
            </View>
            <Text style={styles.gatewayHint}>This opens a real Razorpay payment page. Membership activates only after Razorpay confirms the payment.</Text>
            <TouchableOpacity style={styles.modalPrimaryBtn} onPress={handlePurchase} disabled={!selectedPlan || Boolean(purchasing)}>
              {purchasing ? <ActivityIndicator color="#FFF" /> : <Text style={styles.modalPrimaryText}>Continue to Razorpay</Text>}
            </TouchableOpacity>
            <TouchableOpacity style={styles.modalSecondaryBtn} onPress={() => setGatewayVisible(false)} disabled={Boolean(purchasing)}>
              <Text style={styles.modalSecondaryText}>Cancel</Text>
            </TouchableOpacity>
          </View>
        </View>
      </Modal>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: C.bg },
  scroll: { padding: 16, paddingBottom: 40 },
  title: { fontSize: 20, fontWeight: '800', color: C.text, letterSpacing: 1 },
  subtitle: { fontSize: 13, color: C.textSec, marginTop: 4, marginBottom: 16 },
  popularCard: { borderColor: C.primary, borderWidth: 2 },
  popularBadge: {
    position: 'absolute',
    top: -1,
    right: 16,
    backgroundColor: C.primary,
    paddingHorizontal: 10,
    paddingVertical: 3,
    borderBottomLeftRadius: 6,
    borderBottomRightRadius: 6,
  },
  popularText: { color: '#FFF', fontSize: 9, fontWeight: '800', letterSpacing: 0.5 },
  planName: { fontSize: 18, fontWeight: '700', color: C.text, marginTop: 4 },
  priceRow: { flexDirection: 'row', alignItems: 'baseline', marginTop: 4, gap: 4 },
  price: { fontSize: 28, fontWeight: '900', color: C.primary },
  duration: { fontSize: 13, color: C.textSec },
  features: { marginTop: 12, gap: 6 },
  featureRow: { flexDirection: 'row', alignItems: 'center', gap: 8 },
  featureText: { fontSize: 13, color: C.textSec },
  buyBtn: {
    backgroundColor: C.surface,
    borderRadius: 10,
    paddingVertical: 14,
    alignItems: 'center',
    marginTop: 16,
    borderWidth: 1,
    borderColor: C.border,
  },
  buyBtnPopular: { backgroundColor: C.primary, borderColor: C.primary },
  buyText: { color: '#FFF', fontSize: 14, fontWeight: '700', letterSpacing: 1 },
  cashBtn: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: 6,
    paddingVertical: 10,
    marginTop: 6,
  },
  cashText: { fontSize: 12, color: C.textSec },
  cashCodeBox: { marginTop: 10, backgroundColor: C.elevated, borderRadius: 10, borderWidth: 1, borderColor: C.border, padding: 12 },
  cashCodeLabel: { color: C.textSec, fontSize: 11, textTransform: 'uppercase', letterSpacing: 0.6 },
  cashCodeValue: { color: C.primary, fontSize: 22, fontWeight: '900', letterSpacing: 2, marginTop: 4 },
  cashCodeHint: { color: C.textSec, fontSize: 12, marginTop: 4, lineHeight: 18 },
  pendingBox: { marginTop: 10, backgroundColor: C.elevated, borderRadius: 10, borderWidth: 1, borderColor: C.border, padding: 12 },
  pendingLabel: { color: C.textSec, fontSize: 11, textTransform: 'uppercase', letterSpacing: 0.6 },
  pendingValue: { color: C.text, fontSize: 15, fontWeight: '700', marginTop: 4 },
  pendingHint: { color: C.textSec, fontSize: 12, marginTop: 4, lineHeight: 18 },
  pendingActions: { flexDirection: 'row', gap: 8, marginTop: 10 },
  pendingActionBtn: { flex: 1, alignItems: 'center', justifyContent: 'center', borderRadius: 10, paddingVertical: 12, backgroundColor: C.primary },
  pendingActionBtnSecondary: { backgroundColor: C.surface, borderWidth: 1, borderColor: C.border },
  pendingActionText: { color: '#FFF', fontSize: 12, fontWeight: '700', letterSpacing: 0.4 },
  pendingActionTextSecondary: { color: C.text },
  modalBackdrop: { flex: 1, backgroundColor: C.overlay, justifyContent: 'center', padding: 20 },
  modalCard: { backgroundColor: C.surface, borderRadius: 16, borderWidth: 1, borderColor: C.border, padding: 18 },
  modalTitle: { color: C.text, fontSize: 18, fontWeight: '800' },
  modalSubtitle: { color: C.textSec, fontSize: 13, marginTop: 4 },
  gatewayList: { marginTop: 16, gap: 10 },
  gatewayOption: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', borderRadius: 12, borderWidth: 1, borderColor: C.border, backgroundColor: C.elevated, padding: 14 },
  gatewayOptionActive: { borderColor: C.primary, backgroundColor: C.primary + '12' },
  gatewayCopy: { flex: 1, paddingRight: 12 },
  gatewayTitle: { color: C.text, fontSize: 15, fontWeight: '700' },
  gatewayTitleActive: { color: C.primary },
  gatewaySubtitle: { color: C.textSec, fontSize: 12, marginTop: 3 },
  gatewayHint: { color: C.textSec, fontSize: 12, lineHeight: 18, marginTop: 14 },
  modalPrimaryBtn: { backgroundColor: C.primary, borderRadius: 10, alignItems: 'center', justifyContent: 'center', paddingVertical: 14, marginTop: 18 },
  modalPrimaryText: { color: '#FFF', fontSize: 14, fontWeight: '700', letterSpacing: 0.8, textTransform: 'uppercase' },
  modalSecondaryBtn: { borderRadius: 10, alignItems: 'center', justifyContent: 'center', paddingVertical: 12, marginTop: 8, borderWidth: 1, borderColor: C.border, backgroundColor: C.elevated },
  modalSecondaryText: { color: C.textSec, fontSize: 13, fontWeight: '600' },
});
