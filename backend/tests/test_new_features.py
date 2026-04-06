"""
FitSync Gym API Test Suite - NEW FEATURES (Iteration 2)
Tests: QR Code, Referrals, Broadcasts, Offers, WhatsApp Templates
"""
import pytest
import requests
import os


class TestReferrals:
    """Referral program endpoints"""

    def test_get_referral_code(self, base_url, api_client, member_token):
        """Test GET /api/member/referral-code - member should get referral code"""
        headers = {"Authorization": f"Bearer {member_token}"}
        response = api_client.get(f"{base_url}/api/member/referral-code", headers=headers)
        assert response.status_code == 200, f"Get referral code failed: {response.text}"

        data = response.json()
        assert "referral_code" in data, "Missing referral_code"
        assert "member_id" in data, "Missing member_id"
        assert "member_name" in data, "Missing member_name"
        assert data["referral_code"].startswith("REF-"), f"Invalid referral code format: {data['referral_code']}"
        assert len(data["referral_code"]) > 4, "Referral code too short"

    def test_create_referral(self, base_url, api_client, member_token, gym_id):
        """Test POST /api/gyms/{gym_id}/referrals - member creates referral"""
        headers = {"Authorization": f"Bearer {member_token}"}
        response = api_client.post(
            f"{base_url}/api/gyms/{gym_id}/referrals",
            headers=headers,
            json={
                "referred_phone": "+1-555-TEST-REF",
                "referred_name": "TEST Referred Friend",
            },
        )
        assert response.status_code == 200, f"Create referral failed: {response.text}"

        data = response.json()
        assert "referral_id" in data, "Missing referral_id"
        assert "referrer_member_id" in data, "Missing referrer_member_id"
        assert "referrer_name" in data, "Missing referrer_name"
        assert data["referred_phone"] == "+1-555-TEST-REF", "Phone mismatch"
        assert data["referred_name"] == "TEST Referred Friend", "Name mismatch"
        assert data["status"] == "pending", f"Expected pending status, got {data['status']}"
        assert data["discount_percent"] == 10, f"Expected 10% discount, got {data['discount_percent']}"

        get_response = api_client.get(f"{base_url}/api/gyms/{gym_id}/referrals", headers=headers)
        assert get_response.status_code == 200, "Failed to verify referral persistence"
        referrals = get_response.json()
        assert isinstance(referrals, list), "Referrals should be a list"
        assert any(r["referral_id"] == data["referral_id"] for r in referrals), "Created referral not found in list"

    def test_list_referrals_member(self, base_url, api_client, member_token, gym_id):
        """Test GET /api/gyms/{gym_id}/referrals - member sees only their referrals"""
        headers = {"Authorization": f"Bearer {member_token}"}
        response = api_client.get(f"{base_url}/api/gyms/{gym_id}/referrals", headers=headers)
        assert response.status_code == 200, f"List referrals failed: {response.text}"

        data = response.json()
        assert isinstance(data, list), "Response should be a list"

        if len(data) > 0:
            ref = data[0]
            assert "referral_id" in ref, "Missing referral_id"
            assert "referrer_member_id" in ref, "Missing referrer_member_id"
            assert "referred_phone" in ref, "Missing referred_phone"
            assert "status" in ref, "Missing status"
            assert ref["status"] in ["pending", "converted"], f"Invalid status: {ref['status']}"

    def test_list_referrals_owner(self, base_url, api_client, owner_token, gym_id):
        """Test GET /api/gyms/{gym_id}/referrals - owner sees all gym referrals"""
        headers = {"Authorization": f"Bearer {owner_token}"}
        response = api_client.get(f"{base_url}/api/gyms/{gym_id}/referrals", headers=headers)
        assert response.status_code == 200, f"List referrals (owner) failed: {response.text}"

        data = response.json()
        assert isinstance(data, list), "Response should be a list"

    def test_get_referral_stats(self, base_url, api_client, member_token):
        """Test GET /api/member/referral-stats - member gets referral statistics"""
        headers = {"Authorization": f"Bearer {member_token}"}
        response = api_client.get(f"{base_url}/api/member/referral-stats", headers=headers)
        assert response.status_code == 200, f"Get referral stats failed: {response.text}"

        data = response.json()
        assert "total_referrals" in data, "Missing total_referrals"
        assert "converted" in data, "Missing converted"
        assert "pending" in data, "Missing pending"
        assert "total_discount_earned" in data, "Missing total_discount_earned"
        assert isinstance(data["total_referrals"], int), "total_referrals should be int"
        assert isinstance(data["converted"], int), "converted should be int"
        assert isinstance(data["pending"], int), "pending should be int"
        assert data["total_referrals"] >= data["converted"], "Total should be >= converted"


class TestBroadcasts:
    """Broadcast campaign endpoints"""

    def test_create_broadcast(self, base_url, api_client, owner_token, gym_id):
        """Test POST /api/gyms/{gym_id}/broadcasts - owner creates broadcast"""
        headers = {"Authorization": f"Bearer {owner_token}"}
        response = api_client.post(
            f"{base_url}/api/gyms/{gym_id}/broadcasts",
            headers=headers,
            json={
                "title": "TEST Broadcast Campaign",
                "message": "This is a test broadcast message for all members!",
                "target_segment": "all",
            },
        )
        assert response.status_code == 200, f"Create broadcast failed: {response.text}"

        data = response.json()
        assert "broadcast_id" in data, "Missing broadcast_id"
        assert data["title"] == "TEST Broadcast Campaign", "Title mismatch"
        assert data["message"] == "This is a test broadcast message for all members!", "Message mismatch"
        assert data["target_segment"] == "all", "Segment mismatch"
        assert data["status"] == "queued", f"Expected queued status, got {data['status']}"
        assert "created_at" in data, "Missing created_at"

        get_response = api_client.get(f"{base_url}/api/gyms/{gym_id}/broadcasts", headers=headers)
        assert get_response.status_code == 200, "Failed to verify broadcast persistence"
        broadcasts = get_response.json()
        assert isinstance(broadcasts, list), "Broadcasts should be a list"
        assert any(b["broadcast_id"] == data["broadcast_id"] for b in broadcasts), "Created broadcast not found in list"

    def test_list_broadcasts(self, base_url, api_client, owner_token, gym_id):
        """Test GET /api/gyms/{gym_id}/broadcasts - list all broadcasts"""
        headers = {"Authorization": f"Bearer {owner_token}"}
        response = api_client.get(f"{base_url}/api/gyms/{gym_id}/broadcasts", headers=headers)
        assert response.status_code == 200, f"List broadcasts failed: {response.text}"

        data = response.json()
        assert isinstance(data, list), "Response should be a list"

        if len(data) > 0:
            bc = data[0]
            assert "broadcast_id" in bc, "Missing broadcast_id"
            assert "title" in bc, "Missing title"
            assert "message" in bc, "Missing message"
            assert "target_segment" in bc, "Missing target_segment"
            assert "status" in bc, "Missing status"
            assert bc["status"] in ["queued", "sent"], f"Invalid status: {bc['status']}"

    def test_send_broadcast(self, base_url, api_client, owner_token, gym_id):
        """Test PUT /api/gyms/{gym_id}/broadcasts/{id}/send - send broadcast to members"""
        headers = {"Authorization": f"Bearer {owner_token}"}

        create_response = api_client.post(
            f"{base_url}/api/gyms/{gym_id}/broadcasts",
            headers=headers,
            json={
                "title": "TEST Send Broadcast",
                "message": "Testing broadcast send functionality",
                "target_segment": "active",
            },
        )
        assert create_response.status_code == 200, "Failed to create broadcast for send test"
        broadcast_id = create_response.json()["broadcast_id"]

        send_response = api_client.put(f"{base_url}/api/gyms/{gym_id}/broadcasts/{broadcast_id}/send", headers=headers)
        assert send_response.status_code == 200, f"Send broadcast failed: {send_response.text}"

        data = send_response.json()
        assert "message" in data, "Missing message"
        assert "recipients" in data, "Missing recipients count"
        assert isinstance(data["recipients"], int), "Recipients should be int"
        assert data["recipients"] >= 0, "Recipients should be non-negative"

        get_response = api_client.get(f"{base_url}/api/gyms/{gym_id}/broadcasts", headers=headers)
        broadcasts = get_response.json()
        sent_broadcast = next((b for b in broadcasts if b["broadcast_id"] == broadcast_id), None)
        assert sent_broadcast is not None, "Broadcast not found after sending"
        assert sent_broadcast["status"] == "sent", f"Expected sent status, got {sent_broadcast['status']}"


class TestOffers:
    """Offer campaign endpoints"""

    def test_create_offer(self, base_url, api_client, owner_token, gym_id):
        """Test POST /api/gyms/{gym_id}/offers - owner creates offer"""
        headers = {"Authorization": f"Bearer {owner_token}"}
        response = api_client.post(
            f"{base_url}/api/gyms/{gym_id}/offers",
            headers=headers,
            json={
                "title": "TEST Summer Special",
                "description": "Get 20% off on 3-month membership!",
                "valid_till": "2026-12-31",
                "audience": "all",
            },
        )
        assert response.status_code == 200, f"Create offer failed: {response.text}"

        data = response.json()
        assert "offer_id" in data, "Missing offer_id"
        assert data["title"] == "TEST Summer Special", "Title mismatch"
        assert data["description"] == "Get 20% off on 3-month membership!", "Description mismatch"
        assert data["valid_till"] == "2026-12-31", "Valid till mismatch"
        assert data["audience"] == "all", "Audience mismatch"
        assert data["active"] == True, "Offer should be active by default"

        get_response = api_client.get(f"{base_url}/api/gyms/{gym_id}/offers", headers=headers)
        assert get_response.status_code == 200, "Failed to verify offer persistence"
        offers = get_response.json()
        assert isinstance(offers, list), "Offers should be a list"
        assert any(o["offer_id"] == data["offer_id"] for o in offers), "Created offer not found in list"

    def test_list_offers(self, base_url, api_client, owner_token, gym_id):
        """Test GET /api/gyms/{gym_id}/offers - list all offers"""
        headers = {"Authorization": f"Bearer {owner_token}"}
        response = api_client.get(f"{base_url}/api/gyms/{gym_id}/offers", headers=headers)
        assert response.status_code == 200, f"List offers failed: {response.text}"

        data = response.json()
        assert isinstance(data, list), "Response should be a list"

        if len(data) > 0:
            offer = data[0]
            assert "offer_id" in offer, "Missing offer_id"
            assert "title" in offer, "Missing title"
            assert "description" in offer, "Missing description"
            assert "valid_till" in offer, "Missing valid_till"
            assert "active" in offer, "Missing active"
            assert isinstance(offer["active"], bool), "Active should be boolean"

    def test_toggle_offer(self, base_url, api_client, owner_token, gym_id):
        """Test PUT /api/gyms/{gym_id}/offers/{id}/toggle - toggle offer active status"""
        headers = {"Authorization": f"Bearer {owner_token}"}

        create_response = api_client.post(
            f"{base_url}/api/gyms/{gym_id}/offers",
            headers=headers,
            json={
                "title": "TEST Toggle Offer",
                "description": "Testing toggle functionality",
                "valid_till": "2026-12-31",
                "audience": "all",
            },
        )
        assert create_response.status_code == 200, "Failed to create offer for toggle test"
        offer_id = create_response.json()["offer_id"]
        initial_active = create_response.json()["active"]

        toggle_response = api_client.put(f"{base_url}/api/gyms/{gym_id}/offers/{offer_id}/toggle", headers=headers)
        assert toggle_response.status_code == 200, f"Toggle offer failed: {toggle_response.text}"

        data = toggle_response.json()
        assert "offer_id" in data, "Missing offer_id"
        assert "active" in data, "Missing active"
        assert data["active"] == (not initial_active), "Active status should be toggled"

        get_response = api_client.get(f"{base_url}/api/gyms/{gym_id}/offers", headers=headers)
        offers = get_response.json()
        toggled_offer = next((o for o in offers if o["offer_id"] == offer_id), None)
        assert toggled_offer is not None, "Offer not found after toggle"
        assert toggled_offer["active"] == (not initial_active), "Toggle not persisted"


class TestWhatsAppTemplates:
    """WhatsApp template generation endpoints"""

    def test_generate_renewal_reminder_template(self, base_url, api_client, owner_token, gym_id):
        """Test POST /api/gyms/{gym_id}/whatsapp-templates - renewal_reminder type"""
        headers = {"Authorization": f"Bearer {owner_token}"}
        response = api_client.post(
            f"{base_url}/api/gyms/{gym_id}/whatsapp-templates",
            headers=headers,
            json={
                "template_type": "renewal_reminder",
                "member_name": "John Doe",
                "plan_name": "Premium Monthly",
                "gym_name": "FitSync Gym",
            },
        )
        assert response.status_code == 200, f"Generate renewal template failed: {response.text}"

        data = response.json()
        assert "template" in data, "Missing template"
        assert "whatsapp_url" in data, "Missing whatsapp_url"
        assert "type" in data, "Missing type"
        assert data["type"] == "renewal_reminder", "Type mismatch"
        assert "John Doe" in data["template"], "Member name not in template"
        assert "Premium Monthly" in data["template"], "Plan name not in template"
        assert data["whatsapp_url"].startswith("https://wa.me/"), "Invalid WhatsApp URL format"

    def test_generate_offer_campaign_template(self, base_url, api_client, owner_token, gym_id):
        """Test POST /api/gyms/{gym_id}/whatsapp-templates - offer_campaign type"""
        headers = {"Authorization": f"Bearer {owner_token}"}
        response = api_client.post(
            f"{base_url}/api/gyms/{gym_id}/whatsapp-templates",
            headers=headers,
            json={
                "template_type": "offer_campaign",
                "offer_title": "Summer Sale - 30% OFF",
                "gym_name": "FitSync Gym",
            },
        )
        assert response.status_code == 200, f"Generate offer template failed: {response.text}"

        data = response.json()
        assert "template" in data, "Missing template"
        assert "whatsapp_url" in data, "Missing whatsapp_url"
        assert data["type"] == "offer_campaign", "Type mismatch"
        assert "Summer Sale - 30% OFF" in data["template"], "Offer title not in template"
        assert "FitSync" in data["template"], "Gym name not in template"

    def test_generate_welcome_template(self, base_url, api_client, owner_token, gym_id):
        """Test POST /api/gyms/{gym_id}/whatsapp-templates - welcome type"""
        headers = {"Authorization": f"Bearer {owner_token}"}
        response = api_client.post(
            f"{base_url}/api/gyms/{gym_id}/whatsapp-templates",
            headers=headers,
            json={
                "template_type": "welcome",
                "member_name": "Jane Smith",
                "gym_name": "FitSync Gym",
            },
        )
        assert response.status_code == 200, f"Generate welcome template failed: {response.text}"

        data = response.json()
        assert "template" in data, "Missing template"
        assert data["type"] == "welcome", "Type mismatch"
        assert "Jane Smith" in data["template"], "Member name not in template"
        assert "Welcome" in data["template"], "Welcome message not in template"

    def test_generate_payment_reminder_template(self, base_url, api_client, owner_token, gym_id):
        """Test POST /api/gyms/{gym_id}/whatsapp-templates - payment_reminder type"""
        headers = {"Authorization": f"Bearer {owner_token}"}
        response = api_client.post(
            f"{base_url}/api/gyms/{gym_id}/whatsapp-templates",
            headers=headers,
            json={
                "template_type": "payment_reminder",
                "member_name": "Bob Wilson",
                "plan_name": "Basic Quarterly",
                "gym_name": "FitSync Gym",
            },
        )
        assert response.status_code == 200, f"Generate payment template failed: {response.text}"

        data = response.json()
        assert "template" in data, "Missing template"
        assert data["type"] == "payment_reminder", "Type mismatch"
        assert "Bob Wilson" in data["template"], "Member name not in template"
        assert "payment" in data["template"].lower(), "Payment keyword not in template"
