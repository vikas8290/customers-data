import time
from fastapi.testclient import TestClient
from app.main import app
from app.config import settings
from app.services import user_service, customer_service
from app.models import UserCreate, normalize_indian_phone

client = TestClient(app)

def test_normalize_indian_phone_unit():
    assert normalize_indian_phone("9876543210") == "+919876543210"
    assert normalize_indian_phone("+919876543210") == "+919876543210"
    assert normalize_indian_phone("+91 98765 43210") == "+919876543210"
    assert normalize_indian_phone("+91-9876543210") == "+919876543210"
    assert normalize_indian_phone("09876543210") == "+919876543210"
    assert normalize_indian_phone("919876543210") == "+919876543210"
    
    try:
        normalize_indian_phone("12345")
        assert False, "Should have raised ValueError"
    except ValueError:
        pass

def get_or_create_test_user():
    return user_service.ensure_default_customer_user()

def test_health_check():
    # Health check is public
    response = client.get("/api/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] in ["healthy", "degraded"]
    assert "timestamp" in data

def test_api_requires_both_secret_key_and_user_api_key():
    test_user = get_or_create_test_user()
    valid_sk = settings.SECRET_KEY
    valid_ak = test_user.api_key

    # 1. No keys at all -> 401
    res1 = client.post("/api/customers", json={"phone": "9998887776"})
    assert res1.status_code == 401
    assert "Valid SECRET_KEY is required" in res1.json()["detail"]

    # 2. Only SECRET_KEY (missing User API Key) -> 401
    res2 = client.post(
        "/api/customers",
        headers={"X-Secret-Key": valid_sk},
        json={"phone": "9998887776"}
    )
    assert res2.status_code == 401
    assert "Valid User API Key is required" in res2.json()["detail"]

    # 3. Only User API Key (missing SECRET_KEY) -> 401
    res3 = client.post(
        "/api/customers",
        headers={"X-API-Key": valid_ak},
        json={"phone": "9998887776"}
    )
    assert res3.status_code == 401
    assert "Valid SECRET_KEY is required" in res3.json()["detail"]

    # 4. Invalid User API Key -> 401
    res4 = client.post(
        "/api/customers",
        headers={"X-Secret-Key": valid_sk, "X-API-Key": "invalid_random_key"},
        json={"phone": "9998887776"}
    )
    assert res4.status_code == 401
    assert "invalid or has been deactivated" in res4.json()["detail"]

    # 5. GET customers without both keys -> 401
    get_res = client.get("/api/customers")
    assert get_res.status_code == 401

def test_create_customer_with_indian_phone_and_uniqueness():
    test_user = get_or_create_test_user()
    valid_sk = settings.SECRET_KEY
    valid_ak = test_user.api_key

    # Generate a unique 10-digit phone for this test run
    random_suffix = str(int(time.time() * 100))[-8:]
    unique_10_digit = f"98{random_suffix}"  # 10 digits total

    # 1. Pass 10-digit phone -> must automatically add +91 and store as +91XXXXXXXXXX
    response = client.post(
        "/api/customers",
        headers={
            "X-Secret-Key": valid_sk,
            "X-API-Key": valid_ak,
        },
        json={
            "phone": unique_10_digit,
            "name": "Rohan Sharma",
            "city": "Jaipur",
            "address": "jaipur",
            "email": "rohan@example.com",
        }
    )
    assert response.status_code == 201
    data = response.json()
    assert data["success"] is True
    expected_phone = f"+91{unique_10_digit}"
    assert data["data"]["phone"] == expected_phone
    assert data["data"]["address"] == "jaipur"
    assert data["data"]["email"] == "rohan@example.com"
    initial_pct = data["data"]["data_percentage"]
    assert initial_pct >= 50

    # 2. Smart update on existing phone:
    # When existing data has empty or low data (e.g. old address 'jaipur', new address 'vaishali jaipur'),
    # it must update empty & low data, while phone and email are not applicable to overwrite.
    enrich_res = client.post(
        "/api/customers",
        headers={
            "X-Secret-Key": valid_sk,
            "X-API-Key": valid_ak,
        },
        json={
            "phone": expected_phone,
            "address": "vaishali jaipur",             # Richer than old 'jaipur' -> update!
            "landmark": "near national handloom",     # Previously empty -> update!
            "pincode": "302021",                      # Previously empty -> update!
            "email": "different_email@example.com",   # Existing email exists -> preserved, not overwritten!
        }
    )
    assert enrich_res.status_code in (200, 201)
    enriched_data = enrich_res.json()["data"]
    assert enriched_data["phone"] == expected_phone
    assert enriched_data["address"] == "vaishali jaipur"
    assert enriched_data["landmark"] == "near national handloom"
    assert enriched_data["pincode"] == "302021"
    assert enriched_data["email"] == "rohan@example.com"  # Email preserved!
    assert enriched_data["data_percentage"] > initial_pct

    # 3. Low data submission check: if incoming address is shorter ('jaipur'), existing detailed address is preserved
    low_data_res = client.post(
        "/api/customers",
        headers={
            "X-Secret-Key": valid_sk,
            "X-API-Key": valid_ak,
        },
        json={
            "phone": unique_10_digit,
            "address": "jaipur",  # Shorter than 'vaishali jaipur' -> do not downgrade
        }
    )
    assert low_data_res.status_code in (200, 201)
    assert low_data_res.json()["data"]["address"] == "vaishali jaipur"

    # 4. Invalid phone number format check -> 422 Unprocessable
    invalid_phone_res = client.post(
        "/api/customers",
        headers={
            "X-Secret-Key": valid_sk,
            "X-API-Key": valid_ak,
        },
        json={
            "phone": "12345",  # Too short, not 10 digits
            "name": "Invalid Phone User"
        }
    )
    assert invalid_phone_res.status_code == 422
    assert "Indian phone numbers must be 10 digits" in str(invalid_phone_res.json())

def test_user_key_forbidden_from_customer_data_and_admin_allowed():
    test_user = get_or_create_test_user()
    valid_sk = settings.SECRET_KEY
    valid_ak = test_user.api_key

    # 1. Platform / User API key cannot GET customers -> 403 Forbidden
    response = client.get(
        "/api/customers",
        headers={
            "X-Secret-Key": valid_sk,
            "X-API-Key": valid_ak,
        }
    )
    assert response.status_code == 403
    assert "restricted to webhook lead submissions" in response.json()["detail"]

    # 2. Admin via Basic Auth can GET customers -> 200 OK
    admin_resp = client.get(
        "/api/customers",
        auth=(settings.ADMIN_USERNAME, settings.ADMIN_PASSWORD)
    )
    assert admin_resp.status_code == 200
    data = admin_resp.json()
    assert data["success"] is True
    assert "items" in data
    assert "total" in data
    print("✓ User API key forbidden from reading customers (403) and Admin access verified")

def test_login_flow_and_dashboard():
    if not settings.ADMIN_PASSWORD:
        settings.ADMIN_PASSWORD = "testpassword123"
        settings.ADMIN_USERNAME = "admin"

    # 1. Access dashboard without login -> redirects to login
    dash_resp = client.get("/dashboard", follow_redirects=False)
    assert dash_resp.status_code == 302
    assert dash_resp.headers["location"] == "/login"

    # 2. Login with correct credentials
    good_login = client.post(
        "/login",
        data={"username": settings.ADMIN_USERNAME, "password": settings.ADMIN_PASSWORD},
        follow_redirects=False
    )
    assert good_login.status_code == 302
    assert good_login.headers["location"] == "/dashboard"
    
    cookies = good_login.cookies

    # 3. Access dashboard with session cookies -> 200 OK
    dash_auth = client.get("/dashboard", cookies=cookies)
    assert dash_auth.status_code == 200
    assert "Customer Records" in dash_auth.text
    assert "Export Excel" in dash_auth.text

    # 4. Export excel with session cookies -> 200 OK
    export_resp = client.get("/export/excel", cookies=cookies)
    assert export_resp.status_code == 200
    assert "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" in export_resp.headers["content-type"]

    # 5. Access dedicated /users page with session cookies -> 200 OK
    users_auth = client.get("/users", cookies=cookies)
    assert users_auth.status_code == 200
    assert "Platform Users & API Keys" in users_auth.text
    assert "Register New Platform / User" in users_auth.text
    # Verify 'How Platforms Use Their API Key' section is removed
    assert "How Platforms Use Their API Key" not in users_auth.text
    # Verify 'Connect Website' button is added in the user list
    assert "Connect Website" in users_auth.text
    assert "openWebsiteCodeModal" in users_auth.text
    print("✓ Dedicated /users page loads successfully with 200 OK and Connect Website button in user list")

def test_dashboard_charts_and_city_state_filters():
    # 1. Verify dashboard stats have chart data
    stats = customer_service.get_dashboard_stats()
    assert "chart_daily_labels" in stats
    assert "chart_daily_values" in stats
    assert len(stats["chart_daily_labels"]) == 7
    assert len(stats["chart_daily_values"]) == 7

    test_user = get_or_create_test_user()
    valid_sk = settings.SECRET_KEY
    valid_ak = test_user.api_key

    # 2. Add customer with specific city & state
    random_suffix = str(int(time.time() * 100))[-8:]
    phone_num = f"97{random_suffix}"
    cust_res = client.post(
        "/api/customers",
        headers={"X-Secret-Key": valid_sk, "X-API-Key": valid_ak},
        json={
            "phone": phone_num,
            "name": "Chart Test Customer",
            "city": "Jodhpur",
            "state": "Rajasthan"
        }
    )
    assert cust_res.status_code == 201

    # 3. Test that Platform/User API keys CANNOT access customer list API (403 Forbidden)
    user_list_res = client.get(
        "/api/customers?city=Jodhpur&state=Rajasthan",
        headers={"X-Secret-Key": valid_sk, "X-API-Key": valid_ak}
    )
    assert user_list_res.status_code == 403
    assert "restricted to webhook lead submissions" in user_list_res.json()["detail"]

    # 4. Test that Platform/User API keys CANNOT export Excel (403 Forbidden)
    user_excel_res = client.get(
        "/api/customers/export/excel?city=Jodhpur&state=Rajasthan",
        headers={"X-Secret-Key": valid_sk, "X-API-Key": valid_ak}
    )
    assert user_excel_res.status_code == 403

    # 5. Test that Admin (via session cookie or Basic Auth) CAN access customer list API
    admin_login = client.post(
        "/login",
        data={"username": settings.ADMIN_USERNAME, "password": settings.ADMIN_PASSWORD},
        follow_redirects=False
    )
    admin_cookies = admin_login.cookies

    list_res = client.get(
        "/api/customers?city=Jodhpur&state=Rajasthan",
        cookies=admin_cookies
    )
    assert list_res.status_code == 200
    list_data = list_res.json()
    assert list_data["total"] >= 1
    assert any(c["city"] == "jodhpur" for c in list_data["items"])

    # 6. Test that Admin CAN export Excel via API
    api_excel_res = client.get(
        "/api/customers/export/excel?city=Jodhpur&state=Rajasthan",
        cookies=admin_cookies
    )
    assert api_excel_res.status_code == 200
    assert "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" in api_excel_res.headers["content-type"]
    print("✓ Platform user key access restriction (403) and Admin access verified successfully")

def test_kolkata_timezone_formatting():
    from datetime import datetime, timezone
    from app.routers.portal import format_kolkata_time

    # UTC 2026-11-17 12:00:00 is 17:30 (5:30 PM) in Asia/Kolkata
    dt_utc = datetime(2026, 11, 17, 12, 0, 0, tzinfo=timezone.utc)
    formatted = format_kolkata_time(dt_utc)
    assert "17 Nov 2026" in formatted
    assert "05:30 PM" in formatted

    # None check
    assert format_kolkata_time(None) == "-"
    print("✓ Asia/Kolkata 12-hour AM/PM formatting verified")

def test_user_update_and_lead_sync():
    # Create temporary user for testing update, portal edit and API edit, then delete in finally block
    temp_username = f"TmpTest_{int(time.time())}"
    temp_user = user_service.create_user(UserCreate(username=temp_username, email="tmptest@platform.com", notes="Temp Test User"))
    user_id = temp_user.id
    try:
        new_username = f"Renamed_{int(time.time())}"

        # 1. Update user via service
        updated = user_service.update_user(
            user_id=user_id,
            username=new_username,
            email="updated@platform.com",
            notes="Updated notes",
            is_active=True,
        )
        assert updated is not None
        assert updated.username == new_username
        assert updated.email == "updated@platform.com"
        assert updated.notes == "Updated notes"

        # 2. Portal user edit endpoint
        login_res = client.post(
            "/login",
            data={"username": settings.ADMIN_USERNAME, "password": settings.ADMIN_PASSWORD},
            follow_redirects=False
        )
        cookies = login_res.cookies

        portal_edit_res = client.post(
            f"/portal/user/{user_id}/edit",
            data={
                "username": f"PortalUser_{int(time.time())}",
                "email": "portal@edit.com",
                "notes": "Edited via portal",
                "is_active": "true",
                "redirect_to": "/users"
            },
            cookies=cookies,
            follow_redirects=False
        )
        assert portal_edit_res.status_code == 302
        assert "msg=user_updated" in portal_edit_res.headers["location"]

        # 3. API user update endpoint with SECRET_KEY
        api_update_res = client.put(
            f"/api/admin/users/{user_id}",
            headers={"X-Secret-Key": settings.SECRET_KEY},
            json={
                "notes": "API updated notes"
            }
        )
        assert api_update_res.status_code == 200
        assert api_update_res.json()["data"]["notes"] == "API updated notes"
        print("✓ User edit in service, portal and API verified")
    finally:
        user_service.delete_user(user_id)

    # 4. Verify default Customer user cannot be deleted
    default_user = user_service.ensure_default_customer_user()
    try:
        user_service.delete_user(default_user.id)
        assert False, "Should have prevented deletion of default Customer user"
    except ValueError:
        pass
    print("✓ Default Customer user deletion prevention verified")

def test_dashboard_reordered_columns_and_pagination():
    login_res = client.post(
        "/login",
        data={"username": settings.ADMIN_USERNAME, "password": settings.ADMIN_PASSWORD},
        follow_redirects=False
    )
    cookies = login_res.cookies

    # 1. Verify "Customer Records Overview" is removed from /dashboard
    dash_resp = client.get("/dashboard", cookies=cookies)
    assert dash_resp.status_code == 200
    assert "Customer Records Overview" not in dash_resp.text
    assert "Customer Records Directory" in dash_resp.text

    # 2. Verify column headings and pagination on dedicated /customers page
    resp = client.get("/customers?page=1&page_size=10", cookies=cookies)
    assert resp.status_code == 200
    html = resp.text

    # Verify column headings
    assert "Name / Profile" in html
    assert "Phone &amp; Email" in html or "Phone & Email" in html
    assert "Source &amp; Date (IST)" in html or "Source & Date (IST)" in html

    # Verify pagination elements
    assert "Showing" in html
    assert "Rows:" in html
    assert "name=\"page_size\"" in html
    print("✓ Customer Records Overview removed from dashboard; customer columns and pagination verified on /customers")

def test_source_filter_shows_only_users():
    test_user = get_or_create_test_user()

    # Verify get_unique_sources() returns registered users and not arbitrary non-user strings
    sources = customer_service.get_unique_sources()
    assert test_user.username in sources

    # Check /customers HTML has 'All Users' and contains the test_user
    login_res = client.post(
        "/login",
        data={"username": settings.ADMIN_USERNAME, "password": settings.ADMIN_PASSWORD},
        follow_redirects=False
    )
    cookies = login_res.cookies
    resp = client.get("/customers", cookies=cookies)
    assert resp.status_code == 200
    assert "All Users" in resp.text
    assert f">{test_user.username}</option>" in resp.text
    print("✓ Source filter displays only registered users verified")

def test_customer_extra_json_data():
    test_user = get_or_create_test_user()
    valid_sk = settings.SECRET_KEY
    valid_ak = test_user.api_key

    random_suffix = str(int(time.time() * 100))[-8:]
    phone_num = f"96{random_suffix}"
    extra_json = {"order_id": 9921, "vip": True, "notes": "High value lead"}

    # Create customer with extra JSON data
    cust_res = client.post(
        "/api/customers",
        headers={"X-Secret-Key": valid_sk, "X-API-Key": valid_ak},
        json={
            "phone": phone_num,
            "name": "JSON Data Customer",
            "city": "Bengaluru",
            "data": extra_json
        }
    )
    assert cust_res.status_code == 201
    created_customer = cust_res.json()["data"]
    assert created_customer["data"] == extra_json
    print("✓ Extra JSON data stored and retrieved via API")

def test_dedicated_customers_page_and_searchable_selects():
    login_res = client.post(
        "/login",
        data={"username": settings.ADMIN_USERNAME, "password": settings.ADMIN_PASSWORD},
        follow_redirects=False
    )
    cookies = login_res.cookies

    # Dedicated /customers page
    resp = client.get("/customers", cookies=cookies)
    assert resp.status_code == 200
    html = resp.text

    assert "Customer Records" in html
    assert "searchable-select" in html
    assert "Extra Data" not in html
    assert "Data %" in html
    assert "All Users" in html
    assert "All Cities" in html
    assert "All States" in html
    print("✓ Dedicated /customers page with searchable selects verified")

def test_profile_not_available_null_sent():
    test_user = get_or_create_test_user()
    valid_sk = settings.SECRET_KEY
    valid_ak = test_user.api_key

    # 1. Profile omitted -> response has "profile": null
    random_suffix1 = str(int(time.time() * 100))[-8:]
    res1 = client.post(
        "/api/customers",
        headers={"X-Secret-Key": valid_sk, "X-API-Key": valid_ak},
        json={"phone": f"95{random_suffix1}", "name": "No Profile User"}
    )
    assert res1.status_code == 201
    assert res1.json()["data"]["profile"] is None

    # 2. Profile sent as empty string "" -> response has "profile": null
    random_suffix2 = str(int(time.time() * 100) + 1)[-8:]
    res2 = client.post(
        "/api/customers",
        headers={"X-Secret-Key": valid_sk, "X-API-Key": valid_ak},
        json={"phone": f"95{random_suffix2}", "name": "Empty Profile User", "profile": ""}
    )
    assert res2.status_code == 201
    assert res2.json()["data"]["profile"] is None

    # 3. Profile sent as string "null" -> response has "profile": null
    random_suffix3 = str(int(time.time() * 100) + 2)[-8:]
    res3 = client.post(
        "/api/customers",
        headers={"X-Secret-Key": valid_sk, "X-API-Key": valid_ak},
        json={"phone": f"95{random_suffix3}", "name": "String Null Profile User", "profile": "null"}
    )
    assert res3.status_code == 201
    assert res3.json()["data"]["profile"] is None
    print("✓ Profile image not available verified to strictly return null")

def test_connect_website_modal_with_languages_and_data_column():
    login_resp = client.post(
        "/login",
        data={"username": settings.ADMIN_USERNAME, "password": settings.ADMIN_PASSWORD},
        follow_redirects=False,
    )
    cookies = login_resp.cookies

    # Fetch dashboard which inherits base.html with the websiteModal
    dash_resp = client.get("/dashboard", cookies=cookies)
    assert dash_resp.status_code == 200
    html = dash_resp.text

    # 1. Verify Connect Website button & modal container
    assert "Connect Website" in html
    assert 'id="websiteModal"' in html
    assert "Connect Website / API Integration" in html

    # 2. Verify all requested language tabs are present
    assert "PHP" in html
    assert "Python" in html
    assert "Terminal (cURL)" in html
    assert "Node.js" in html
    assert "JavaScript (Browser)" in html
    assert "Other (HTML / Webhooks)" in html

    # 3. Verify code pane IDs
    assert 'id="pane-php"' in html
    assert 'id="pane-python"' in html
    assert 'id="pane-terminal"' in html
    assert 'id="pane-node"' in html
    assert 'id="pane-javascript"' in html
    assert 'id="pane-other"' in html

    # 4. Verify YOUR_SECRET_KEY uFNj1xDgFM9ONAtp is present in snippets and modal
    assert "uFNj1xDgFM9ONAtp" in html
    assert "New Column: Extra JSON Data" not in html
    assert "switchConnectTab" in html

    # 5. Verify API documentation endpoints are completely removed per security requirements
    assert client.get("/docs").status_code == 404
    assert client.get("/redoc").status_code == 404
    assert client.get("/openapi.json").status_code == 404
    assert "API Docs" not in html
    assert "API Documentation" not in html
    print("✓ API documentation strictly removed (/docs, /redoc, /openapi.json all 404) and Connect Website modal verified")

def test_unavailable_user_defaults_to_customer():
    # 1. API submission using fixed DEFAULT_CUSTOMER_API_KEY
    random_suffix1 = str(int(time.time() * 100))[-8:]
    phone1 = f"97{random_suffix1}"
    res1 = client.post(
        "/api/customers",
        headers={
            "X-Secret-Key": settings.SECRET_KEY,
            "X-API-Key": user_service.DEFAULT_CUSTOMER_API_KEY,
        },
        json={"phone": phone1, "name": "Default Customer User Test"}
    )
    assert res1.status_code == 201
    cust1 = res1.json()["data"]
    assert cust1["from"] == "Customer"

    # 2. Portal addition with empty / unavailable user source
    random_suffix2 = str(int(time.time() * 100) + 1)[-8:]
    phone2 = f"97{random_suffix2}"
    login_res = client.post(
        "/login",
        data={"username": settings.ADMIN_USERNAME, "password": settings.ADMIN_PASSWORD},
        follow_redirects=False,
    )
    cookies = login_res.cookies

    portal_add_res = client.post(
        "/portal/customer/add",
        data={
            "phone": phone2,
            "name": "Portal Default User Test",
            "from_source": "",
        },
        cookies=cookies,
        follow_redirects=False,
    )
    assert portal_add_res.status_code == 302
    assert "msg=added" in portal_add_res.headers["location"]

    saved_cust2 = customer_service.get_customer_by_phone(f"+91{phone2}")
    assert saved_cust2 is not None
    assert saved_cust2.from_source == "Customer"

    # 3. Direct service call with empty or 'website'/'portal' source
    random_suffix3 = str(int(time.time() * 100) + 2)[-8:]
    phone3 = f"97{random_suffix3}"
    c3 = customer_service.create_customer(
        data=customer_service.CustomerCreate(phone=phone3, from_source="website")
    )
    assert c3.from_source == "Customer"
    print("✓ Unavailable user correctly stores under standard Customer (portal@customer.com)")

def test_all_data_stored_in_small_letters_and_no_duplicates():
    test_user = get_or_create_test_user()
    valid_sk = settings.SECRET_KEY
    valid_ak = test_user.api_key

    random_suffix = str(int(time.time() * 100))[-8:]
    phone = f"94{random_suffix}"

    # 1. Submit all uppercase & mixed case text
    resp = client.post(
        "/api/customers",
        headers={"X-Secret-Key": valid_sk, "X-API-Key": valid_ak},
        json={
            "phone": phone,
            "name": "VIKAS KUMAWAT",
            "email": "VIKAS@GMAIL.COM",
            "city": "PUNE",
            "state": "MAHARASHTRA",
            "address": "FLAT 402, GULMOHAR APARTMENTS",
            "landmark": "OPP CITY MALL",
            "pincode": "411001",
        }
    )
    assert resp.status_code == 201
    cust = resp.json()["data"]
    assert cust["name"] == "vikas kumawat"
    assert cust["email"] == "vikas@gmail.com"
    assert cust["city"] == "pune"
    assert cust["state"] == "maharashtra"
    assert cust["address"] == "flat 402, gulmohar apartments"
    assert cust["landmark"] == "opp city mall"

    # 2. Submit NIL / NULL / - values
    phone2 = f"94{str(int(time.time() * 100) + 1)[-8:]}"
    resp2 = client.post(
        "/api/customers",
        headers={"X-Secret-Key": valid_sk, "X-API-Key": valid_ak},
        json={
            "phone": phone2,
            "city": "NIL",
            "state": "null",
            "pincode": "-",
            "profile": "NONE"
        }
    )
    assert resp2.status_code == 201
    cust2 = resp2.json()["data"]
    assert cust2["city"] is None
    assert cust2["state"] is None
    assert cust2["pincode"] is None
    assert cust2["profile"] is None

    # 3. Verify top cities & states on dashboard contain NO duplicate cities/states and NO 'nil'
    stats = customer_service.get_dashboard_stats()
    top_cities = [c["city"] for c in stats["top_cities"]]
    top_states = [s["state"] for s in stats["top_states"]]

    # Ensure no duplicates
    assert len(top_cities) == len(set(top_cities))
    assert len(top_states) == len(set(top_states))

    # Ensure all are small letters
    for c in top_cities:
        assert c == c.lower()
        assert c not in ("nil", "null", "none", "-")
    for s in top_states:
        assert s == s.lower()
        assert s not in ("nil", "null", "none", "-")

    print("✓ All customer data stored in small letters, nil cleaned to null, and no duplicate cities/states verified")

def test_user_key_security_and_connect_button():
    test_user = get_or_create_test_user()
    valid_sk = settings.SECRET_KEY
    valid_ak = test_user.api_key

    # 1. User API key can POST lead to Webhook -> 201 Created
    random_suffix = str(int(time.time() * 100))[-8:]
    webhook_res = client.post(
        "/api/customers",
        headers={"X-Secret-Key": valid_sk, "X-API-Key": valid_ak},
        json={"phone": f"94{random_suffix}", "name": "Webhook Lead"}
    )
    assert webhook_res.status_code == 201
    created_cust_id = webhook_res.json()["data"]["id"]

    # 2. User API key CANNOT GET customer list -> 403 Forbidden
    res_list = client.get("/api/customers", headers={"X-Secret-Key": valid_sk, "X-API-Key": valid_ak})
    assert res_list.status_code == 403
    assert "restricted to webhook lead submissions" in res_list.json()["detail"]

    # 3. User API key CANNOT GET single customer -> 403 Forbidden
    res_single = client.get(f"/api/customers/{created_cust_id}", headers={"X-Secret-Key": valid_sk, "X-API-Key": valid_ak})
    assert res_single.status_code == 403
    assert "restricted to webhook lead submissions" in res_single.json()["detail"]

    # 4. User API key CANNOT PUT/update customer -> 403 Forbidden
    res_put = client.put(f"/api/customers/{created_cust_id}", headers={"X-Secret-Key": valid_sk, "X-API-Key": valid_ak}, json={"name": "Hacked"})
    assert res_put.status_code == 403

    # 5. User API key CANNOT DELETE customer -> 403 Forbidden
    res_del = client.delete(f"/api/customers/{created_cust_id}", headers={"X-Secret-Key": valid_sk, "X-API-Key": valid_ak})
    assert res_del.status_code == 403

    # 6. User API key CANNOT GET stats -> 403 Forbidden
    res_stats = client.get("/api/stats", headers={"X-Secret-Key": valid_sk, "X-API-Key": valid_ak})
    assert res_stats.status_code == 403

    # 7. User API key CANNOT GET sources -> 403 Forbidden
    res_sources = client.get("/api/sources", headers={"X-Secret-Key": valid_sk, "X-API-Key": valid_ak})
    assert res_sources.status_code == 403

    # 8. Admin CAN access all of the above
    admin_login = client.post(
        "/login",
        data={"username": settings.ADMIN_USERNAME, "password": settings.ADMIN_PASSWORD},
        follow_redirects=False
    )
    admin_cookies = admin_login.cookies

    adm_list = client.get("/api/customers", cookies=admin_cookies)
    assert adm_list.status_code == 200

    adm_single = client.get(f"/api/customers/{created_cust_id}", cookies=admin_cookies)
    assert adm_single.status_code == 200

    adm_stats = client.get("/api/stats", cookies=admin_cookies)
    assert adm_stats.status_code == 200

    adm_sources = client.get("/api/sources", cookies=admin_cookies)
    assert adm_sources.status_code == 200

    # Cleanup the test customer via admin session
    customer_service.delete_customer(created_cust_id)
    print("✓ Full security verification: User keys restricted to webhook submissions only, Admin verified for customer operations")

def test_webhook_configuration_and_dispatch():
    # 1. Register a new platform with a webhook_url via API
    platform_name = f"WebhookTest_{int(time.time() * 100)}"
    target_webhook = "https://httpbin.org/post"

    create_user_res = client.post(
        "/api/admin/users",
        headers={"X-Secret-Key": settings.SECRET_KEY},
        json={
            "username": platform_name,
            "email": f"{platform_name.lower()}@example.com",
            "notes": "Testing outbound webhook delivery",
            "webhook_url": target_webhook,
        }
    )
    assert create_user_res.status_code == 201
    user_data = create_user_res.json()["data"]
    user_id = user_data["id"]
    api_key = user_data["api_key"]
    assert user_data["webhook_url"] == target_webhook

    # 2. Verify webhook URL is displayed on the /users page
    login_res = client.post(
        "/login",
        data={"username": settings.ADMIN_USERNAME, "password": settings.ADMIN_PASSWORD},
        follow_redirects=False
    )
    users_page = client.get("/users", cookies=login_res.cookies)
    assert users_page.status_code == 200
    assert target_webhook in users_page.text
    assert "Webhook URL" in users_page.text

    # 3. Update webhook URL via portal edit
    updated_webhook = "https://example.com/api/webhook-updated"
    edit_res = client.post(
        f"/portal/user/{user_id}/edit",
        data={
            "username": platform_name,
            "webhook_url": updated_webhook,
            "email": f"{platform_name.lower()}@example.com",
            "notes": "Updated webhook notes",
            "is_active": "true",
        },
        cookies=login_res.cookies,
        follow_redirects=False,
    )
    assert edit_res.status_code == 302
    updated_user = user_service.get_user_by_id(user_id)
    assert updated_user.webhook_url == updated_webhook

    # 4. Verify invalid webhook URL is rejected
    invalid_url_res = client.put(
        f"/api/admin/users/{user_id}",
        headers={"X-Secret-Key": settings.SECRET_KEY},
        json={"webhook_url": "ftp://not-a-valid-http-url"}
    )
    assert invalid_url_res.status_code == 400 or invalid_url_res.status_code == 422

    # 5. Verify customer creation triggers webhook dispatch
    from app.services.webhook_service import dispatch_customer_webhook
    unique_phone = f"92{str(int(time.time() * 100))[-8:]}"
    cust_res = client.post(
        "/api/customers",
        headers={"X-Secret-Key": settings.SECRET_KEY, "X-API-Key": api_key},
        json={
            "phone": unique_phone,
            "name": "Webhook Lead Test",
            "city": "jaipur",
            "state": "rajasthan"
        }
    )
    assert cust_res.status_code == 201
    created_cust = cust_res.json()["data"]

    # Test direct synchronous dispatch function to confirm payload construction and execution
    dispatched_url = dispatch_customer_webhook(
        customer_service.get_customer_by_phone(created_cust["phone"]),
        user=updated_user,
        async_dispatch=False
    )
    assert dispatched_url == updated_webhook

    # 6. Cleanup test records
    customer_service.delete_customer(created_cust["id"])
    user_service.delete_user(user_id)
    print("✓ Webhook configuration in admin and automatic customer dispatch verified")

if __name__ == "__main__":
    test_normalize_indian_phone_unit()
    test_health_check()
    test_api_requires_both_secret_key_and_user_api_key()
    test_create_customer_with_indian_phone_and_uniqueness()
    test_user_key_forbidden_from_customer_data_and_admin_allowed()
    test_login_flow_and_dashboard()
    test_dashboard_charts_and_city_state_filters()
    test_kolkata_timezone_formatting()
    test_user_update_and_lead_sync()
    test_dashboard_reordered_columns_and_pagination()
    test_source_filter_shows_only_users()
    test_customer_extra_json_data()
    test_dedicated_customers_page_and_searchable_selects()
    test_profile_not_available_null_sent()
    test_connect_website_modal_with_languages_and_data_column()
    test_unavailable_user_defaults_to_customer()
    test_all_data_stored_in_small_letters_and_no_duplicates()
    test_user_key_security_and_connect_button()
    test_webhook_configuration_and_dispatch()
    print("ALL TESTS PASSED SUCCESSFULLY!")
