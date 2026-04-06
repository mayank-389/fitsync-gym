import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  View,
  Text,
  StyleSheet,
  ScrollView,
  TouchableOpacity,
  TextInput,
  Alert,
  RefreshControl,
  ActivityIndicator,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useAuth } from '../../src/context/AuthContext';
import { api } from '../../src/utils/api';
import { C } from '../../src/utils/colors';
import { Card, EmptyState, LoadingScreen, PrimaryButton, SectionHeader } from '../../src/components/ui';

const PRESET_OPTIONS = [
  { id: 'monthly', label: 'Monthly', days: 30 },
  { id: 'quarterly', label: 'Quarterly', days: 90 },
  { id: 'half_yearly', label: 'Half-Yearly', days: 180 },
  { id: 'yearly', label: 'Yearly', days: 365 },
  { id: 'custom', label: 'Custom', days: null },
];

const formatDuration = (days: number) => {
  if (days === 30) return 'Monthly - 30 days';
  if (days === 90) return 'Quarterly - 90 days';
  if (days === 180) return 'Half-Yearly - 180 days';
  if (days === 365) return 'Yearly - 365 days';
  return `${days} days`;
};

export default function OwnerPlans() {
  const { user } = useAuth();
  const [plans, setPlans] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [busyPlanId, setBusyPlanId] = useState<string | null>(null);
  const [selectedPreset, setSelectedPreset] = useState('monthly');
  const [planName, setPlanName] = useState('Monthly Membership');
  const [durationDays, setDurationDays] = useState('30');
  const [price, setPrice] = useState('');

  const canManagePlans = Boolean(user?.gym_id);
  const activeCount = useMemo(() => plans.filter(plan => plan.active).length, [plans]);

  const fetchPlans = useCallback(async () => {
    if (!user?.gym_id) {
      setLoading(false);
      setRefreshing(false);
      return;
    }
    try {
      const result = await api.get(`/api/gyms/${user.gym_id}/plans/manage`);
      setPlans(result);
    } catch (e: any) {
      Alert.alert('Error', e.message || 'Could not load plans');
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, [user?.gym_id]);

  useEffect(() => {
    fetchPlans();
  }, [fetchPlans]);

  const handlePreset = (presetId: string) => {
    const preset = PRESET_OPTIONS.find(item => item.id === presetId);
    if (!preset) return;
    setSelectedPreset(presetId);
    if (preset.days) {
      setDurationDays(String(preset.days));
      setPlanName(`${preset.label} Membership`);
    } else {
      setDurationDays('');
      setPlanName('Custom Membership');
    }
  };

  const handleCreatePlan = async () => {
    const duration = parseInt(durationDays, 10);
    const parsedPrice = parseFloat(price);

    if (!planName.trim()) {
      Alert.alert('Missing name', 'Please enter a plan name.');
      return;
    }
    if (!duration || duration <= 0) {
      Alert.alert('Invalid duration', 'Please enter the number of days for this plan.');
      return;
    }
    if (Number.isNaN(parsedPrice) || parsedPrice < 0) {
      Alert.alert('Invalid price', 'Please enter a valid plan price.');
      return;
    }

    setSaving(true);
    try {
      const created = await api.post(`/api/gyms/${user?.gym_id}/plans`, {
        plan_name: planName.trim(),
        duration_days: duration,
        price: parsedPrice,
        active: true,
      });
      setPlans(prev => [created, ...prev]);
      setPrice('');
      handlePreset(selectedPreset);
      Alert.alert('Plan created', 'Members in this gym can now see this plan.');
    } catch (e: any) {
      Alert.alert('Error', e.message || 'Could not create plan');
    } finally {
      setSaving(false);
    }
  };

  const handleToggleActive = async (plan: any) => {
    setBusyPlanId(plan.plan_id);
    try {
      const updated = await api.put(`/api/gyms/${user?.gym_id}/plans/${plan.plan_id}`, { active: !plan.active });
      setPlans(prev => prev.map(item => (item.plan_id === plan.plan_id ? updated : item)));
    } catch (e: any) {
      Alert.alert('Error', e.message || 'Could not update plan');
    } finally {
      setBusyPlanId(null);
    }
  };

  const handleDeletePlan = (plan: any) => {
    Alert.alert(
      'Delete plan?',
      `Members will no longer see "${plan.plan_name}".`,
      [
        { text: 'Cancel', style: 'cancel' },
        {
          text: 'Delete',
          style: 'destructive',
          onPress: async () => {
            setBusyPlanId(plan.plan_id);
            try {
              await api.del(`/api/gyms/${user?.gym_id}/plans/${plan.plan_id}`);
              setPlans(prev => prev.filter(item => item.plan_id !== plan.plan_id));
            } catch (e: any) {
              Alert.alert('Error', e.message || 'Could not delete plan');
            } finally {
              setBusyPlanId(null);
            }
          },
        },
      ]
    );
  };

  if (loading) return <LoadingScreen />;

  if (!canManagePlans) {
    return (
      <SafeAreaView style={styles.container}>
        <View style={styles.emptyWrap}>
          <EmptyState
            icon="albums-outline"
            title="Create your gym first"
            subtitle="Plans become available after owner onboarding creates a gym."
          />
        </View>
      </SafeAreaView>
    );
  }

  return (
    <SafeAreaView style={styles.container}>
      <ScrollView
        contentContainerStyle={styles.scroll}
        refreshControl={
          <RefreshControl
            refreshing={refreshing}
            onRefresh={() => {
              setRefreshing(true);
              fetchPlans();
            }}
            tintColor={C.primary}
          />
        }
        keyboardShouldPersistTaps="handled"
      >
        <Text style={styles.title}>MEMBERSHIP PLANS</Text>
        <Text style={styles.subtitle}>
          Build your own monthly, quarterly, yearly, or custom packages for this gym.
        </Text>

        <Card>
          <SectionHeader title="Create Plan" />
          <View style={styles.presetRow}>
            {PRESET_OPTIONS.map(option => (
              <TouchableOpacity
                key={option.id}
                style={[styles.presetChip, selectedPreset === option.id && styles.presetChipActive]}
                onPress={() => handlePreset(option.id)}
              >
                <Text style={[styles.presetText, selectedPreset === option.id && styles.presetTextActive]}>
                  {option.label}
                </Text>
              </TouchableOpacity>
            ))}
          </View>

          <Text style={styles.inputLabel}>Plan Name</Text>
          <TextInput
            testID="owner-plan-name"
            style={styles.input}
            placeholder="Monthly Membership"
            placeholderTextColor={C.textDis}
            value={planName}
            onChangeText={setPlanName}
          />

          <View style={styles.inlineInputs}>
            <View style={{ flex: 1 }}>
              <Text style={styles.inputLabel}>Duration (days)</Text>
              <TextInput
                testID="owner-plan-duration"
                style={styles.input}
                placeholder="30"
                placeholderTextColor={C.textDis}
                value={durationDays}
                onChangeText={setDurationDays}
                keyboardType="number-pad"
              />
            </View>
            <View style={{ flex: 1 }}>
              <Text style={styles.inputLabel}>Price</Text>
              <TextInput
                testID="owner-plan-price"
                style={styles.input}
                placeholder="1999"
                placeholderTextColor={C.textDis}
                value={price}
                onChangeText={setPrice}
                keyboardType="decimal-pad"
              />
            </View>
          </View>

          <PrimaryButton
            testID="owner-create-plan"
            title={saving ? 'Creating...' : 'Create Plan'}
            onPress={handleCreatePlan}
            loading={saving}
            style={{ marginTop: 8 }}
          />
          <Text style={styles.helperText}>
            Active plans are visible to members in their Plans tab automatically.
          </Text>
        </Card>

        <SectionHeader title="Your Plans" action={`${activeCount} live`} />
        {plans.length === 0 ? (
          <EmptyState
            icon="albums-outline"
            title="No plans yet"
            subtitle="Create your first membership package and members will see it in their app."
          />
        ) : (
          plans.map(plan => {
            const busy = busyPlanId === plan.plan_id;
            return (
              <Card key={plan.plan_id}>
                <View style={styles.planTopRow}>
                  <View style={{ flex: 1 }}>
                    <Text style={styles.planName}>{plan.plan_name}</Text>
                    <Text style={styles.planMeta}>{formatDuration(plan.duration_days)}</Text>
                  </View>
                  <View
                    style={[
                      styles.statusBadge,
                      plan.active ? styles.statusBadgeActive : styles.statusBadgeInactive,
                    ]}
                  >
                    <Text
                      style={[
                        styles.statusText,
                        plan.active ? styles.statusTextActive : styles.statusTextInactive,
                      ]}
                    >
                      {plan.active ? 'LIVE' : 'HIDDEN'}
                    </Text>
                  </View>
                </View>
                <View style={styles.priceRow}>
                  <Text style={styles.price}>Rs {Number(plan.price).toLocaleString('en-IN')}</Text>
                  <Text style={styles.priceHint}>Members in this gym only</Text>
                </View>
                <View style={styles.actionRow}>
                  <TouchableOpacity
                    style={[styles.secondaryBtn, plan.active && styles.secondaryBtnActive]}
                    onPress={() => handleToggleActive(plan)}
                    disabled={busy}
                  >
                    {busy ? (
                      <ActivityIndicator color={plan.active ? C.warning : C.success} />
                    ) : (
                      <Text style={[styles.secondaryBtnText, plan.active && styles.secondaryBtnTextActive]}>
                        {plan.active ? 'Hide' : 'Publish'}
                      </Text>
                    )}
                  </TouchableOpacity>
                  <TouchableOpacity style={styles.deleteBtn} onPress={() => handleDeletePlan(plan)} disabled={busy}>
                    <Text style={styles.deleteBtnText}>Delete</Text>
                  </TouchableOpacity>
                </View>
              </Card>
            );
          })
        )}
      </ScrollView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: C.bg },
  scroll: { padding: 16, paddingBottom: 40 },
  emptyWrap: { flex: 1, justifyContent: 'center', paddingHorizontal: 16 },
  title: { fontSize: 20, fontWeight: '800', color: C.text, letterSpacing: 1 },
  subtitle: { fontSize: 13, color: C.textSec, marginTop: 4, marginBottom: 16 },
  presetRow: { flexDirection: 'row', flexWrap: 'wrap', gap: 8, marginBottom: 14 },
  presetChip: {
    paddingHorizontal: 12,
    paddingVertical: 8,
    borderRadius: 999,
    backgroundColor: C.elevated,
    borderWidth: 1,
    borderColor: C.border,
  },
  presetChipActive: { backgroundColor: C.primary + '20', borderColor: C.primary },
  presetText: { color: C.textSec, fontSize: 12, fontWeight: '600' },
  presetTextActive: { color: C.primary },
  inputLabel: {
    fontSize: 11,
    fontWeight: '700',
    color: C.textSec,
    letterSpacing: 0.5,
    marginBottom: 6,
    marginTop: 8,
    textTransform: 'uppercase',
  },
  input: {
    backgroundColor: C.elevated,
    borderRadius: 10,
    borderWidth: 1,
    borderColor: C.border,
    color: C.text,
    paddingHorizontal: 14,
    paddingVertical: 13,
    fontSize: 15,
  },
  inlineInputs: { flexDirection: 'row', gap: 10 },
  helperText: { color: C.textSec, fontSize: 12, lineHeight: 18, marginTop: 10 },
  planTopRow: { flexDirection: 'row', alignItems: 'flex-start', gap: 12 },
  planName: { color: C.text, fontSize: 17, fontWeight: '700' },
  planMeta: { color: C.textSec, fontSize: 12, marginTop: 4 },
  statusBadge: { paddingHorizontal: 10, paddingVertical: 4, borderRadius: 999, borderWidth: 1 },
  statusBadgeActive: { backgroundColor: C.success + '20', borderColor: C.success },
  statusBadgeInactive: { backgroundColor: C.textDis + '20', borderColor: C.textDis },
  statusText: { fontSize: 10, fontWeight: '800', letterSpacing: 0.6 },
  statusTextActive: { color: C.success },
  statusTextInactive: { color: C.textSec },
  priceRow: { marginTop: 14 },
  price: { color: C.primary, fontSize: 26, fontWeight: '900' },
  priceHint: { color: C.textSec, fontSize: 12, marginTop: 2 },
  actionRow: { flexDirection: 'row', gap: 10, marginTop: 16 },
  secondaryBtn: {
    flex: 1,
    borderRadius: 10,
    borderWidth: 1,
    borderColor: C.border,
    backgroundColor: C.surface,
    alignItems: 'center',
    justifyContent: 'center',
    paddingVertical: 12,
    minHeight: 46,
  },
  secondaryBtnActive: { borderColor: C.warning, backgroundColor: C.warning + '10' },
  secondaryBtnText: {
    color: C.success,
    fontSize: 13,
    fontWeight: '700',
    textTransform: 'uppercase',
    letterSpacing: 0.8,
  },
  secondaryBtnTextActive: { color: C.warning },
  deleteBtn: {
    flex: 1,
    borderRadius: 10,
    borderWidth: 1,
    borderColor: C.error,
    backgroundColor: C.error + '10',
    alignItems: 'center',
    justifyContent: 'center',
    paddingVertical: 12,
  },
  deleteBtnText: {
    color: C.error,
    fontSize: 13,
    fontWeight: '700',
    textTransform: 'uppercase',
    letterSpacing: 0.8,
  },
});
