import React, { useEffect, useState, useCallback } from 'react';
import { View, Text, StyleSheet, ScrollView, TextInput, TouchableOpacity, Alert, RefreshControl, Linking } from 'react-native';
import { useAuth } from '../../src/context/AuthContext';
import { SafeAreaView } from 'react-native-safe-area-context';
import { Ionicons } from '@expo/vector-icons';
import { C } from '../../src/utils/colors';
import { api } from '../../src/utils/api';
import { Card, LoadingScreen, PrimaryButton, SectionHeader, EmptyState } from '../../src/components/ui';

type Tab = 'broadcasts' | 'offers' | 'whatsapp' | 'referrals';

export default function OwnerEngage() {
  const { user } = useAuth();
  const [tab, setTab] = useState<Tab>('broadcasts');
  const [broadcasts, setBroadcasts] = useState<any[]>([]);
  const [offers, setOffers] = useState<any[]>([]);
  const [referrals, setReferrals] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);

  const [bcTitle, setBcTitle] = useState('');
  const [bcMsg, setBcMsg] = useState('');
  const [bcSegment, setBcSegment] = useState('all');

  const [ofTitle, setOfTitle] = useState('');
  const [ofDesc, setOfDesc] = useState('');
  const [ofDate, setOfDate] = useState('');

  const [waType, setWaType] = useState('renewal_reminder');
  const [waName, setWaName] = useState('');
  const [waPlan, setWaPlan] = useState('');
  const [waOffer, setWaOffer] = useState('');
  const [waResult, setWaResult] = useState<any>(null);

  const fetchData = useCallback(async () => {
    if (!user?.gym_id) return;
    try {
      const [b, o, r] = await Promise.all([
        api.get(`/api/gyms/${user.gym_id}/broadcasts`),
        api.get(`/api/gyms/${user.gym_id}/offers`),
        api.get(`/api/gyms/${user.gym_id}/referrals`),
      ]);
      setBroadcasts(b);
      setOffers(o);
      setReferrals(r);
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

  const createBroadcast = async () => {
    if (!bcTitle || !bcMsg) {
      Alert.alert('Error', 'Title and message required');
      return;
    }
    try {
      await api.post(`/api/gyms/${user?.gym_id}/broadcasts`, { title: bcTitle, message: bcMsg, target_segment: bcSegment });
      setBcTitle('');
      setBcMsg('');
      Alert.alert('Success', 'Broadcast created');
      fetchData();
    } catch (e: any) {
      Alert.alert('Error', e.message);
    }
  };

  const sendBroadcast = async (id: string) => {
    try {
      const res = await api.put(`/api/gyms/${user?.gym_id}/broadcasts/${id}/send`);
      Alert.alert('Sent', res.message);
      fetchData();
    } catch (e: any) {
      Alert.alert('Error', e.message);
    }
  };

  const createOffer = async () => {
    if (!ofTitle || !ofDesc) {
      Alert.alert('Error', 'Title and description required');
      return;
    }
    try {
      await api.post(`/api/gyms/${user?.gym_id}/offers`, {
        title: ofTitle,
        description: ofDesc,
        valid_till: ofDate || new Date(Date.now() + 30 * 86400000).toISOString().split('T')[0],
      });
      setOfTitle('');
      setOfDesc('');
      setOfDate('');
      Alert.alert('Success', 'Offer created');
      fetchData();
    } catch (e: any) {
      Alert.alert('Error', e.message);
    }
  };

  const toggleOffer = async (id: string) => {
    try {
      await api.put(`/api/gyms/${user?.gym_id}/offers/${id}/toggle`);
      fetchData();
    } catch (e: any) {
      Alert.alert('Error', e.message);
    }
  };

  const generateTemplate = async () => {
    try {
      const res = await api.post(`/api/gyms/${user?.gym_id}/whatsapp-templates`, {
        template_type: waType,
        member_name: waName,
        plan_name: waPlan,
        offer_title: waOffer,
      });
      setWaResult(res);
    } catch (e: any) {
      Alert.alert('Error', e.message);
    }
  };

  const convertReferral = async (id: string) => {
    try {
      await api.put(`/api/gyms/${user?.gym_id}/referrals/${id}/convert`);
      Alert.alert('Success', 'Referral converted!');
      fetchData();
    } catch (e: any) {
      Alert.alert('Error', e.message);
    }
  };

  if (loading) return <LoadingScreen />;

  const tabs: { key: Tab; label: string; icon: string }[] = [
    { key: 'broadcasts', label: 'Broadcasts', icon: 'megaphone' },
    { key: 'offers', label: 'Offers', icon: 'pricetag' },
    { key: 'whatsapp', label: 'WhatsApp', icon: 'logo-whatsapp' },
    { key: 'referrals', label: 'Referrals', icon: 'gift' },
  ];

  const segments = ['all', 'active', 'expired', 'expiring'];
  const waTypes = [
    { key: 'renewal_reminder', label: 'Renewal' },
    { key: 'offer_campaign', label: 'Offer' },
    { key: 'welcome', label: 'Welcome' },
    { key: 'payment_reminder', label: 'Payment' },
  ];

  return (
    <SafeAreaView style={styles.container}>
      <Text style={styles.title}>ENGAGE</Text>
      <ScrollView horizontal showsHorizontalScrollIndicator={false} style={styles.tabScroll} contentContainerStyle={styles.tabRow}>
        {tabs.map(t => (
          <TouchableOpacity key={t.key} testID={`engage-tab-${t.key}`} style={[styles.tab, tab === t.key && styles.tabActive]} onPress={() => setTab(t.key)}>
            <Ionicons name={t.icon as any} size={16} color={tab === t.key ? C.primary : C.textDis} />
            <Text style={[styles.tabText, tab === t.key && styles.tabTextActive]}>{t.label}</Text>
          </TouchableOpacity>
        ))}
      </ScrollView>
      <ScrollView refreshControl={<RefreshControl refreshing={refreshing} onRefresh={() => { setRefreshing(true); fetchData(); }} tintColor={C.primary} />} contentContainerStyle={styles.scroll}>

        {tab === 'broadcasts' && (
          <>
            <Card>
              <Text style={styles.formTitle}>NEW BROADCAST</Text>
              <TextInput testID="bc-title" style={styles.input} placeholder="Title" placeholderTextColor={C.textDis} value={bcTitle} onChangeText={setBcTitle} />
              <TextInput testID="bc-message" style={[styles.input, { height: 80 }]} placeholder="Message..." placeholderTextColor={C.textDis} value={bcMsg} onChangeText={setBcMsg} multiline />
              <Text style={styles.segLabel}>TARGET</Text>
              <View style={styles.segRow}>
                {segments.map(s => (
                  <TouchableOpacity key={s} testID={`seg-${s}`} style={[styles.segBtn, bcSegment === s && styles.segActive]} onPress={() => setBcSegment(s)}>
                    <Text style={[styles.segText, bcSegment === s && styles.segTextActive]}>{s}</Text>
                  </TouchableOpacity>
                ))}
              </View>
              <PrimaryButton testID="create-broadcast-btn" title="CREATE BROADCAST" onPress={createBroadcast} style={{ marginTop: 8 }} />
            </Card>
            <SectionHeader title="Campaign History" />
            {broadcasts.length === 0 ? <EmptyState icon="megaphone-outline" title="No Broadcasts" subtitle="Create your first broadcast campaign" /> :
              broadcasts.map(bc => (
                <Card key={bc.broadcast_id}>
                  <View style={styles.bcRow}>
                    <View style={{ flex: 1 }}>
                      <Text style={styles.bcTitle}>{bc.title}</Text>
                      <Text style={styles.bcMsg} numberOfLines={2}>{bc.message}</Text>
                      <Text style={styles.bcMeta}>{bc.target_segment} • {bc.status}{bc.recipients ? ` • ${bc.recipients} sent` : ''}</Text>
                    </View>
                    {bc.status === 'queued' && (
                      <TouchableOpacity testID={`send-bc-${bc.broadcast_id}`} style={styles.sendBtn} onPress={() => sendBroadcast(bc.broadcast_id)}>
                        <Ionicons name="send" size={14} color="#FFF" />
                      </TouchableOpacity>
                    )}
                  </View>
                </Card>
              ))}
          </>
        )}

        {tab === 'offers' && (
          <>
            <Card>
              <Text style={styles.formTitle}>NEW OFFER</Text>
              <TextInput testID="offer-title" style={styles.input} placeholder="Offer title" placeholderTextColor={C.textDis} value={ofTitle} onChangeText={setOfTitle} />
              <TextInput testID="offer-desc" style={[styles.input, { height: 60 }]} placeholder="Description..." placeholderTextColor={C.textDis} value={ofDesc} onChangeText={setOfDesc} multiline />
              <TextInput testID="offer-date" style={styles.input} placeholder="Valid till (YYYY-MM-DD)" placeholderTextColor={C.textDis} value={ofDate} onChangeText={setOfDate} />
              <PrimaryButton testID="create-offer-btn" title="CREATE OFFER" onPress={createOffer} style={{ marginTop: 4 }} />
            </Card>
            <SectionHeader title="Active Offers" />
            {offers.length === 0 ? <EmptyState icon="pricetag-outline" title="No Offers" subtitle="Create offers to engage members" /> :
              offers.map(o => (
                <Card key={o.offer_id}>
                  <View style={styles.offerRow}>
                    <View style={{ flex: 1 }}>
                      <Text style={styles.offerTitle}>{o.title}</Text>
                      <Text style={styles.offerDesc} numberOfLines={2}>{o.description}</Text>
                      <Text style={styles.offerMeta}>Till {o.valid_till?.split('T')[0] || 'N/A'} • {o.audience}</Text>
                    </View>
                    <TouchableOpacity testID={`toggle-offer-${o.offer_id}`} style={[styles.toggleBtn, { backgroundColor: o.active ? C.success + '20' : C.error + '20' }]} onPress={() => toggleOffer(o.offer_id)}>
                      <Text style={[styles.toggleText, { color: o.active ? C.success : C.error }]}>{o.active ? 'ON' : 'OFF'}</Text>
                    </TouchableOpacity>
                  </View>
                </Card>
              ))}
          </>
        )}

        {tab === 'whatsapp' && (
          <Card>
            <View style={styles.waHeader}>
              <Ionicons name="logo-whatsapp" size={24} color="#25D366" />
              <Text style={styles.formTitle}> WHATSAPP TEMPLATES</Text>
            </View>
            <Text style={styles.segLabel}>TEMPLATE TYPE</Text>
            <View style={styles.segRow}>
              {waTypes.map(t => (
                <TouchableOpacity key={t.key} testID={`wa-type-${t.key}`} style={[styles.segBtn, waType === t.key && styles.segActive]} onPress={() => { setWaType(t.key); setWaResult(null); }}>
                  <Text style={[styles.segText, waType === t.key && styles.segTextActive]}>{t.label}</Text>
                </TouchableOpacity>
              ))}
            </View>
            <TextInput testID="wa-name" style={styles.input} placeholder="Member name" placeholderTextColor={C.textDis} value={waName} onChangeText={setWaName} />
            {(waType === 'renewal_reminder' || waType === 'payment_reminder') && (
              <TextInput testID="wa-plan" style={styles.input} placeholder="Plan name" placeholderTextColor={C.textDis} value={waPlan} onChangeText={setWaPlan} />
            )}
            {waType === 'offer_campaign' && (
              <TextInput testID="wa-offer" style={styles.input} placeholder="Offer title" placeholderTextColor={C.textDis} value={waOffer} onChangeText={setWaOffer} />
            )}
            <PrimaryButton testID="generate-wa-btn" title="GENERATE TEMPLATE" onPress={generateTemplate} />
            {waResult && (
              <View style={styles.waResult}>
                <Text style={styles.waTemplate}>{waResult.template}</Text>
                <TouchableOpacity testID="open-whatsapp-btn" style={styles.waOpenBtn} onPress={() => Linking.openURL(waResult.whatsapp_url)}>
                  <Ionicons name="logo-whatsapp" size={16} color="#FFF" />
                  <Text style={styles.waOpenText}>Open in WhatsApp</Text>
                </TouchableOpacity>
              </View>
            )}
          </Card>
        )}

        {tab === 'referrals' && (
          <>
            <SectionHeader title="Member Referrals" />
            {referrals.length === 0 ? <EmptyState icon="gift-outline" title="No Referrals" subtitle="Members haven't sent referrals yet" /> :
              referrals.map(r => (
                <Card key={r.referral_id}>
                  <View style={styles.refRow}>
                    <View style={{ flex: 1 }}>
                      <Text style={styles.refName}>{r.referrer_name} → {r.referred_name || r.referred_phone}</Text>
                      <Text style={styles.refMeta}>{r.status} • {new Date(r.created_at).toLocaleDateString()}</Text>
                    </View>
                    {r.status === 'pending' && (
                      <TouchableOpacity testID={`convert-ref-${r.referral_id}`} style={styles.convertBtn} onPress={() => convertReferral(r.referral_id)}>
                        <Ionicons name="checkmark" size={14} color="#FFF" />
                        <Text style={styles.convertText}>Convert</Text>
                      </TouchableOpacity>
                    )}
                  </View>
                </Card>
              ))}
          </>
        )}
      </ScrollView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: C.bg },
  title: { fontSize: 20, fontWeight: '800', color: C.text, letterSpacing: 1, paddingHorizontal: 16, paddingTop: 8 },
  tabScroll: { maxHeight: 50, marginTop: 8 },
  tabRow: { paddingHorizontal: 16, gap: 8 },
  tab: { flexDirection: 'row', alignItems: 'center', gap: 6, paddingHorizontal: 14, paddingVertical: 8, borderRadius: 8, backgroundColor: C.surface, borderWidth: 1, borderColor: C.border },
  tabActive: { backgroundColor: C.primary + '20', borderColor: C.primary },
  tabText: { fontSize: 12, fontWeight: '600', color: C.textDis },
  tabTextActive: { color: C.primary },
  scroll: { padding: 16, paddingBottom: 40 },
  formTitle: { fontSize: 12, fontWeight: '700', color: C.textSec, letterSpacing: 1, marginBottom: 10 },
  input: { backgroundColor: C.elevated, borderRadius: 8, padding: 12, color: C.text, marginBottom: 8, borderWidth: 1, borderColor: C.border, fontSize: 14 },
  segLabel: { fontSize: 10, fontWeight: '700', color: C.textDis, letterSpacing: 1, marginBottom: 6, marginTop: 4 },
  segRow: { flexDirection: 'row', gap: 6, marginBottom: 10, flexWrap: 'wrap' },
  segBtn: { paddingHorizontal: 12, paddingVertical: 6, borderRadius: 6, backgroundColor: C.surface, borderWidth: 1, borderColor: C.border },
  segActive: { backgroundColor: C.primary + '20', borderColor: C.primary },
  segText: { fontSize: 11, fontWeight: '600', color: C.textDis, textTransform: 'capitalize' },
  segTextActive: { color: C.primary },
  bcRow: { flexDirection: 'row', alignItems: 'center' },
  bcTitle: { fontSize: 14, fontWeight: '700', color: C.text },
  bcMsg: { fontSize: 12, color: C.textSec, marginTop: 2 },
  bcMeta: { fontSize: 10, color: C.textDis, marginTop: 4, textTransform: 'uppercase' },
  sendBtn: { width: 36, height: 36, borderRadius: 8, backgroundColor: C.primary, alignItems: 'center', justifyContent: 'center' },
  offerRow: { flexDirection: 'row', alignItems: 'center' },
  offerTitle: { fontSize: 14, fontWeight: '700', color: C.text },
  offerDesc: { fontSize: 12, color: C.textSec, marginTop: 2 },
  offerMeta: { fontSize: 10, color: C.textDis, marginTop: 4 },
  toggleBtn: { paddingHorizontal: 12, paddingVertical: 6, borderRadius: 6 },
  toggleText: { fontSize: 11, fontWeight: '700' },
  waHeader: { flexDirection: 'row', alignItems: 'center', marginBottom: 12 },
  waResult: { marginTop: 16, backgroundColor: C.elevated, borderRadius: 8, padding: 12, borderWidth: 1, borderColor: C.border },
  waTemplate: { color: C.text, fontSize: 13, lineHeight: 20 },
  waOpenBtn: { flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 8, backgroundColor: '#25D366', borderRadius: 8, paddingVertical: 10, marginTop: 12 },
  waOpenText: { color: '#FFF', fontWeight: '700', fontSize: 13 },
  refRow: { flexDirection: 'row', alignItems: 'center' },
  refName: { fontSize: 13, fontWeight: '600', color: C.text },
  refMeta: { fontSize: 11, color: C.textDis, marginTop: 2 },
  convertBtn: { flexDirection: 'row', alignItems: 'center', gap: 4, backgroundColor: C.success, borderRadius: 6, paddingHorizontal: 10, paddingVertical: 6 },
  convertText: { color: '#FFF', fontSize: 11, fontWeight: '600' },
});
