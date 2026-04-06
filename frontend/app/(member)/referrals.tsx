import React, { useEffect, useState, useCallback } from 'react';
import { View, Text, StyleSheet, ScrollView, TextInput, TouchableOpacity, Alert, Share, RefreshControl } from 'react-native';
import { useAuth } from '../../src/context/AuthContext';
import { SafeAreaView } from 'react-native-safe-area-context';
import { Ionicons } from '@expo/vector-icons';
import { C } from '../../src/utils/colors';
import { api } from '../../src/utils/api';
import { Card, LoadingScreen, PrimaryButton, SectionHeader, EmptyState } from '../../src/components/ui';

export default function MemberReferrals() {
  const { user } = useAuth();
  const [refCode, setRefCode] = useState('');
  const [stats, setStats] = useState<any>(null);
  const [referrals, setReferrals] = useState<any[]>([]);
  const [phone, setPhone] = useState('');
  const [refName, setRefName] = useState('');
  const [loading, setLoading] = useState(true);
  const [sending, setSending] = useState(false);
  const [refreshing, setRefreshing] = useState(false);

  const fetchData = useCallback(async () => {
    if (!user?.gym_id) return;
    try {
      const [code, st, refs] = await Promise.all([
        api.get('/api/member/referral-code'),
        api.get('/api/member/referral-stats'),
        api.get(`/api/gyms/${user.gym_id}/referrals`),
      ]);
      setRefCode(code.referral_code);
      setStats(st);
      setReferrals(refs);
    } catch (e) {
      console.error(e);
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, [user?.gym_id]);

  useEffect(() => {
    fetchData();
  }, [fetchData]);

  const handleSendReferral = async () => {
    if (!phone.trim()) {
      Alert.alert('Error', 'Phone number required');
      return;
    }
    setSending(true);
    try {
      await api.post(`/api/gyms/${user?.gym_id}/referrals`, { referred_phone: phone, referred_name: refName });
      Alert.alert('Success', 'Referral sent!');
      setPhone('');
      setRefName('');
      fetchData();
    } catch (e: any) {
      Alert.alert('Error', e.message);
    } finally {
      setSending(false);
    }
  };

  const handleShareCode = async () => {
    try {
      await Share.share({ message: `Join my gym on FitSync! Use my referral code: ${refCode}\nWe both get rewards!` });
    } catch {}
  };

  if (loading) return <LoadingScreen />;

  return (
    <SafeAreaView style={styles.container}>
      <ScrollView
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={() => { setRefreshing(true); fetchData(); }} tintColor={C.primary} />}
        contentContainerStyle={styles.scroll}
      >
        <Text style={styles.title}>REFERRALS</Text>
        <Text style={styles.subtitle}>Refer friends & earn 10% discount per conversion</Text>

        <Card style={{ marginTop: 12 }}>
          <Text style={styles.cardLabel}>YOUR REFERRAL CODE</Text>
          <View style={styles.codeRow}>
            <Text style={styles.codeText}>{refCode}</Text>
            <TouchableOpacity testID="share-referral-btn" onPress={handleShareCode} style={styles.shareCodeBtn}>
              <Ionicons name="share-social" size={18} color="#FFF" />
            </TouchableOpacity>
          </View>
        </Card>

        {stats && (
          <View style={styles.statsRow}>
            <Card style={{ flex: 1 }}>
              <Text style={styles.statValue}>{stats.total_referrals}</Text>
              <Text style={styles.statLabel}>Total Sent</Text>
            </Card>
            <Card style={{ flex: 1 }}>
              <Text style={[styles.statValue, { color: C.success }]}>{stats.converted}</Text>
              <Text style={styles.statLabel}>Converted</Text>
            </Card>
            <Card style={{ flex: 1 }}>
              <Text style={[styles.statValue, { color: C.warning }]}>{stats.total_discount_earned}%</Text>
              <Text style={styles.statLabel}>Discount</Text>
            </Card>
          </View>
        )}

        <SectionHeader title="Refer a Friend" />
        <Card>
          <TextInput
            testID="referral-name"
            style={styles.input}
            placeholder="Friend's name"
            placeholderTextColor={C.textDis}
            value={refName}
            onChangeText={setRefName}
          />
          <TextInput
            testID="referral-phone"
            style={styles.input}
            placeholder="Friend's phone number"
            placeholderTextColor={C.textDis}
            value={phone}
            onChangeText={setPhone}
            keyboardType="phone-pad"
          />
          <PrimaryButton testID="send-referral-btn" title="SEND REFERRAL" onPress={handleSendReferral} loading={sending} />
        </Card>

        <SectionHeader title="Referral History" />
        {referrals.length === 0 ? (
          <EmptyState icon="people-outline" title="No Referrals Yet" subtitle="Start referring friends to earn discounts!" />
        ) : referrals.map((ref: any) => (
          <Card key={ref.referral_id}>
            <View style={styles.refRow}>
              <View style={[styles.refIcon, { backgroundColor: ref.status === 'converted' ? C.success + '20' : C.warning + '20' }]}>
                <Ionicons name={ref.status === 'converted' ? 'checkmark-circle' : 'hourglass'} size={16} color={ref.status === 'converted' ? C.success : C.warning} />
              </View>
              <View style={{ flex: 1 }}>
                <Text style={styles.refName}>{ref.referred_name || ref.referred_phone}</Text>
                <Text style={styles.refDate}>{new Date(ref.created_at).toLocaleDateString()}</Text>
              </View>
              <View style={[styles.refBadge, { backgroundColor: ref.status === 'converted' ? C.success + '20' : C.warning + '20' }]}>
                <Text style={[styles.refBadgeText, { color: ref.status === 'converted' ? C.success : C.warning }]}>{ref.status.toUpperCase()}</Text>
              </View>
            </View>
          </Card>
        ))}
      </ScrollView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: C.bg },
  scroll: { padding: 16, paddingBottom: 40 },
  title: { fontSize: 20, fontWeight: '800', color: C.text, letterSpacing: 1 },
  subtitle: { fontSize: 13, color: C.textSec, marginTop: 4 },
  cardLabel: { fontSize: 10, fontWeight: '700', color: C.textDis, letterSpacing: 1, marginBottom: 8 },
  codeRow: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' },
  codeText: { fontSize: 24, fontWeight: '900', color: C.primary, letterSpacing: 3 },
  shareCodeBtn: { width: 40, height: 40, borderRadius: 10, backgroundColor: C.primary, alignItems: 'center', justifyContent: 'center' },
  statsRow: { flexDirection: 'row', gap: 8, marginTop: 12 },
  statValue: { fontSize: 24, fontWeight: '900', color: C.text },
  statLabel: { fontSize: 10, color: C.textSec, marginTop: 2 },
  input: { backgroundColor: C.elevated, borderRadius: 8, padding: 12, color: C.text, marginBottom: 10, borderWidth: 1, borderColor: C.border },
  refRow: { flexDirection: 'row', alignItems: 'center', gap: 10 },
  refIcon: { width: 32, height: 32, borderRadius: 8, alignItems: 'center', justifyContent: 'center' },
  refName: { fontSize: 14, fontWeight: '600', color: C.text },
  refDate: { fontSize: 11, color: C.textDis },
  refBadge: { paddingHorizontal: 8, paddingVertical: 3, borderRadius: 4 },
  refBadgeText: { fontSize: 9, fontWeight: '700' },
});
