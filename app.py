import streamlit as st

# Performance optimizations
st.set_page_config(
    page_title="KMA GROUP OF TAILORING SHOP",
    page_icon="🪡",
    layout="wide",
    initial_sidebar_state="expanded"
)
import psycopg2
from datetime import datetime
import hashlib
import os
from database import (
    init_database, get_db_connection, execute_query, create_booking_with_items,
    get_customer_by_phone, get_or_create_customer_by_phone, get_all_cutting_masters, 
    get_all_tailors, normalize_phone_e164, get_bookings_filtered
)
from auth import authenticate_user, create_user, get_user_role, create_session, validate_session_token, delete_session, cleanup_expired_sessions, authenticate_superadmin_only, authenticate_shop_user_only, update_session_shop_context
from utils.cookie_manager import set_session_cookie, get_session_cookie, delete_session_cookie
from utils.modern_css_system import (
    apply_login_css_only, apply_authenticated_css, create_custom_card, create_status_badge, create_metric_card,
    create_sidebar_brand_header, create_sidebar_user_info, create_sidebar_nav_header,
    create_sidebar_divider, create_sidebar_footer, get_navigation_config
)
from utils.validators import validate_mobile, validate_amount, validate_name, validate_business_rules
from utils.ui_components import select_with_add_button
from utils.shops import get_all_shops, get_shop_by_id
from utils.lightweight_pwa import init_lightweight_pwa
from utils.whatsapp import send_whatsapp_message, format_whatsapp_invoice_message, format_whatsapp_ready_message

# Initialize database only once per session to improve performance
if 'database_initialized' not in st.session_state:
    try:
        st.session_state.database_initialized = init_database()
        if st.session_state.database_initialized:
            print("✅ Database initialized successfully!")
        else:
            print("⚠️ Database initialization failed, will retry during app usage")
    except Exception as e:
        print("⚠️ Database initialization encountered an error: {str(e)}")
        print("App will continue to start, database operations will retry as needed")
        st.session_state.database_initialized = False


def render_sticky_header():
    """Render sticky header with live counters across all pages"""
    current_page = st.session_state.get('current_page', 'dashboard')
    
    try:
        conn = get_db_connection()
        if not conn:
            booked_orders = in_cutting = in_stitching = stitching_queue_count = deliveries_pending = feedback_pending = qa_pending = 0
        else:
            cursor = conn.cursor()
            shop_id = st.session_state.get('current_shop_id', 1)
            
            cursor.execute("SELECT COUNT(*) FROM bookings WHERE shop_id = %s AND status = 'booked'", (shop_id,))
            result = cursor.fetchone()
            booked_orders = result[0] if result else 0
            
            cursor.execute("SELECT COUNT(*) FROM bookings WHERE shop_id = %s AND status = 'cutting'", (shop_id,))
            result = cursor.fetchone()
            in_cutting = result[0] if result else 0
            
            # Stitching Queue = tailors with pending QA status (not sent to QA yet)
            cursor.execute("""
                SELECT COUNT(*) FROM stitching_process sp
                JOIN bookings b ON sp.booking_id = b.id
                WHERE b.shop_id = %s AND sp.shop_id = %s
                AND sp.qa_check_status = 'pending'
            """, (shop_id, shop_id))
            result = cursor.fetchone()
            stitching_queue_count = result[0] if result else 0
            
            # In Stitching = items actively being stitched (in stitching_process table)
            cursor.execute("""
                SELECT COUNT(DISTINCT sp.booking_id) FROM stitching_process sp
                JOIN bookings b ON sp.booking_id = b.id
                WHERE b.shop_id = %s AND sp.shop_id = %s
                AND sp.stitching_status IN ('pending', 'in_progress')
            """, (shop_id, shop_id))
            result = cursor.fetchone()
            in_stitching = result[0] if result else 0
            
            cursor.execute("""
                SELECT COUNT(*) FROM bookings b
                JOIN stitching_process sp ON b.id = sp.booking_id
                WHERE b.shop_id = %s AND sp.shop_id = %s
                AND sp.stitching_status = 'completed'
                AND (sp.qa_check_status = 'submitted' OR sp.qa_check_status = 'failed')
            """, (shop_id, shop_id))
            result = cursor.fetchone()
            qa_pending = result[0] if result else 0
            
            cursor.execute("""
                SELECT COUNT(DISTINCT b.id) FROM bookings b
                JOIN stitching_process sp ON b.id = sp.booking_id
                LEFT JOIN delivery_process d ON b.id = d.booking_id
                WHERE b.shop_id = %s AND sp.shop_id = %s
                AND b.status = 'ready' AND sp.qa_check_status = 'passed' AND d.booking_id IS NULL
            """, (shop_id, shop_id))
            result = cursor.fetchone()
            deliveries_pending = result[0] if result else 0
            
            cursor.execute("""
                SELECT COUNT(DISTINCT d.booking_id) FROM delivery_process d
                JOIN bookings b ON d.booking_id = b.id
                WHERE b.shop_id = %s AND d.shop_id = %s
                AND d.actual_delivery_date <= CURRENT_DATE - INTERVAL '7 days'
                AND (d.customer_feedback IS NULL OR d.customer_feedback = '')
            """, (shop_id, shop_id))
            result = cursor.fetchone()
            feedback_pending = result[0] if result else 0
            
            cursor.close()
            conn.close()
    except Exception as e:
        booked_orders = in_cutting = in_stitching = stitching_queue_count = deliveries_pending = feedback_pending = qa_pending = 0
    
    st.markdown("""
    <style>
    .sticky-header {
        position: sticky;
        top: 0;
        z-index: 999;
        background: white;
        padding: 0.75rem 0;
        box-shadow: 0 2px 8px rgba(0,0,0,0.1);
        margin: -1rem -1rem 1.5rem -1rem;
    }
    .counter-container {
        display: flex;
        gap: 0.5rem;
        overflow-x: auto;
        padding: 0 1rem;
        scrollbar-width: thin;
    }
    .counter-card {
        min-width: 140px;
        padding: 0.75rem 1rem;
        background: #f8fafc;
        border-radius: 8px;
        cursor: pointer;
        transition: all 0.2s;
        border: 2px solid transparent;
        text-align: center;
    }
    .counter-card:hover {
        background: #e2e8f0;
        transform: translateY(-2px);
        box-shadow: 0 4px 8px rgba(0,0,0,0.1);
    }
    .counter-card.active {
        background: #10b981;
        color: white;
        border-color: #059669;
    }
    .counter-icon {
        font-size: 1.25rem;
        margin-bottom: 0.25rem;
    }
    .counter-number {
        font-size: 1.5rem;
        font-weight: 700;
        margin: 0.25rem 0;
    }
    .counter-label {
        font-size: 0.75rem;
        opacity: 0.8;
        white-space: nowrap;
    }
    @media (max-width: 1024px) {
        .counter-container {
            justify-content: center;
            flex-wrap: wrap;
            gap: 0.75rem;
        }
        .counter-card {
            min-width: 140px;
            max-width: 160px;
            flex: 0 1 auto;
        }
    }
    @media (max-width: 768px) {
        .counter-container {
            justify-content: center;
            flex-wrap: wrap;
        }
        .counter-card {
            min-width: 120px;
            max-width: 140px;
        }
    }
    </style>
    """, unsafe_allow_html=True)
    
    counters = [
        {'icon': '📋', 'label': 'Booked Orders', 'count': booked_orders, 'page': 'booked_orders'},
        {'icon': '✂️', 'label': 'In Cutting', 'count': in_cutting, 'page': 'cutting'},
        {'icon': '🧵', 'label': 'In Stitching', 'count': in_stitching, 'page': 'in_stitching'},
        {'icon': '📋', 'label': 'Stitching Queue', 'count': stitching_queue_count, 'page': 'stitching_queue'},
        {'icon': '🔍', 'label': 'QA/QC Check', 'count': qa_pending, 'page': 'stitching_qa'},
        {'icon': '📦', 'label': 'Deliveries Pending', 'count': deliveries_pending, 'page': 'delivery'},
        {'icon': '💬', 'label': 'Customer Feedback', 'count': feedback_pending, 'page': 'delivery_feedback'},
    ]
    
    cols = st.columns(len(counters))
    for idx, counter in enumerate(counters):
        with cols[idx]:
            # Get current tabs for precise highlighting
            cutting_tab = st.session_state.get('cutting_tab', 'New Cutting Task')
            stitching_tab = st.session_state.get('stitching_tab', 'New Stitching Task')
            delivery_tab = st.session_state.get('delivery_tab', 'Ready for Delivery')
            
            is_active = (
                (current_page == 'cutting' and counter['page'] == 'booked_orders' and cutting_tab == 'New Cutting Task') or
                (current_page == 'cutting' and counter['page'] == 'cutting' and cutting_tab == 'Cutting Queue') or
                (current_page == 'stitching' and counter['page'] == 'in_stitching' and stitching_tab == 'New Stitching Task') or
                (current_page == 'stitching' and counter['page'] == 'stitching_queue' and stitching_tab == 'Stitching Queue') or
                (current_page == 'stitching' and counter['page'] == 'stitching_qa' and stitching_tab == 'QA/QC Check') or
                (current_page == 'delivery' and counter['page'] == 'delivery' and delivery_tab == 'Ready for Delivery') or
                (current_page == 'delivery' and counter['page'] == 'delivery_feedback' and delivery_tab == 'Customer Feedback')
            )
            
            button_label = f"{counter['icon']}\n\n**{counter['count']}**\n\n{counter['label']}"
            
            if st.button(button_label, key=f"sticky_header_{counter['page']}", use_container_width=True, type="primary" if is_active else "secondary"):
                if counter['page'] == 'booked_orders':
                    st.session_state['current_page'] = 'cutting'
                    st.session_state['cutting_tab'] = 'New Cutting Task'
                elif counter['page'] == 'cutting':
                    st.session_state['current_page'] = 'cutting'
                    st.session_state['cutting_tab'] = 'Cutting Queue'
                elif counter['page'] == 'in_stitching':
                    st.session_state['current_page'] = 'stitching'
                    st.session_state['stitching_tab'] = 'New Stitching Task'
                elif counter['page'] == 'stitching_queue':
                    st.session_state['current_page'] = 'stitching'
                    st.session_state['stitching_tab'] = 'Stitching Queue'
                elif counter['page'] == 'stitching_qa':
                    st.session_state['current_page'] = 'stitching'
                    st.session_state['stitching_tab'] = 'QA/QC Check'
                elif counter['page'] == 'delivery':
                    st.session_state['current_page'] = 'delivery'
                    st.session_state['delivery_tab'] = 'Ready for Delivery'
                elif counter['page'] == 'delivery_feedback':
                    st.session_state['current_page'] = 'delivery'
                    st.session_state['delivery_tab'] = 'Customer Feedback'
                st.rerun()


def show_shop_selection_screen():
    """Show enhanced shop selection screen for super admin and sub admin with green bar design"""
    # Fix white space at top - apply ONLY to this page container
    st.markdown("""
    <style>
    /* Fix top whitespace for Super Admin page ONLY - using unique identifier */
    [data-testid="stAppViewContainer"] > .main > .block-container {
        padding-top: 0.5rem !important;
        margin-top: 0 !important;
    }
    
    /* Additional mobile responsive fix */
    @media (max-width: 768px) {
        [data-testid="stAppViewContainer"] > .main > .block-container {
            padding-top: 0.25rem !important;
        }
    }
    
    .page-background {
        background: #f8fafc;
        min-height: 100vh;
    }
    .shop-card {
        background: white; 
        padding: 1.5rem; 
        border-radius: 8px; 
        margin: 0.75rem 0; 
        border-left: 6px solid #10b981;
        box-shadow: 0 2px 4px rgba(0, 0, 0, 0.1);
        transition: transform 0.2s ease, box-shadow 0.2s ease;
    }
    .shop-card:hover {
        transform: translateY(-2px);
        box-shadow: 0 4px 8px rgba(0, 0, 0, 0.15);
    }
    .header-card {
        background: white;
        padding: 2.5rem;
        border-radius: 12px;
        box-shadow: 0 4px 12px rgba(0, 0, 0, 0.1);
        text-align: center;
        margin: 0.5rem 0 2rem 0;
        border-top: 4px solid #10b981;
    }
    </style>
    """, unsafe_allow_html=True)
    
    col1, col2, col3 = st.columns([1, 3, 1])
    
    with col2:
        # Get user role from session
        user_role = st.session_state.get('user_role', 'super_admin')
        
        # Enhanced Header with role-specific title
        if user_role == 'sub_admin':
            portal_title = "👨‍💼 SUB ADMIN PORTAL"
            portal_subtitle = "Manage Fazza Tailoring Shops"
        else:
            portal_title = "👑 SUPER ADMIN PORTAL"
            portal_subtitle = "Select a shop to manage or view combined reports"
        
        st.markdown(f"""
        <div class="header-card">
            <h1 style="color: #1f2937; font-size: 2rem; font-weight: 700; margin-bottom: 0.5rem;">🏢 KMA GROUP OF TAILORING SHOP</h1>
            <h2 style="color: #10b981; font-size: 1.5rem; font-weight: 600; margin-bottom: 0.5rem;">{portal_title}</h2>
            <p style="color: #6b7280; font-size: 1rem; margin-bottom: 0;">{portal_subtitle}</p>
        </div>
        """, unsafe_allow_html=True)
        
        # Get all shops
        all_shops = get_all_shops()
        
        # Filter shops based on role
        if user_role == 'sub_admin':
            # Sub admin can only access Shop03 and Shop05
            shops = [shop for shop in all_shops if shop['id'] in [3, 5]]
        else:
            # Super admin can access all shops
            shops = all_shops
        
        if shops:
            # Combined Reports button at the top - label changes based on role
            if user_role == 'sub_admin':
                report_button_label = "📊 View Combined Reports (Fazza Shops)"
            else:
                report_button_label = "📊 View Combined Reports (All Shops)"
            
            if st.button(report_button_label, key="combined_reports", use_container_width=True, type="primary"):
                st.session_state.show_combined_reports = True
                st.session_state.current_shop_id = None
                st.rerun()
            
            st.markdown("<br>", unsafe_allow_html=True)
            st.markdown("### 🏪 Select Shop to Enter:")
            
            # Create enhanced shop selection cards with green bars
            for shop in shops:
                with st.container():
                    col_left, col_right = st.columns([4, 1])
                    
                    with col_left:
                        st.markdown(f"""
                        <div class="shop-card">
                            <h3 style="margin: 0; color: #1f2937; font-size: 1.3rem; font-weight: 600;">{shop['name']}</h3>
                            <p style="margin: 0.5rem 0 0 0; color: #6b7280; font-size: 0.95rem;">📍 {shop['city']} • Shop Code: {shop['code']}</p>
                        </div>
                        """, unsafe_allow_html=True)
                    
                    with col_right:
                        if st.button(f"Enter Shop", key=f"enter_shop_{shop['id']}", use_container_width=True):
                            # Set shop context for super admin
                            st.session_state.current_shop_id = shop['id']
                            st.session_state.shop_info = shop
                            st.session_state.show_combined_reports = False
                            st.session_state.current_page = "dashboard"  # Set to dashboard when entering shop
                            
                            # Update session in database
                            session_token = get_session_cookie()
                            if session_token:
                                update_session_shop_context(session_token, shop['id'])
                            
                            # Preserve session token before clearing query params
                            existing_session = st.query_params.get('session')
                            
                            # Set URL to Super Admin shop format
                            st.query_params.clear()
                            st.query_params.path = f"superadmin/{shop['code'].lower()}/dashboard"
                            
                            # Restore session token to query params
                            if existing_session:
                                st.query_params['session'] = existing_session
                            
                            st.success(f"✅ Entered {shop['name']}! Redirecting to Super Admin dashboard...")
                            st.rerun()
            
            # Logout option
            st.markdown("<br><br>", unsafe_allow_html=True)
            col_logout1, col_logout2, col_logout3 = st.columns([1, 1, 1])
            with col_logout2:
                if st.button("🚪 Logout", use_container_width=True, type="secondary"):
                    # Clear session from database
                    session_token = get_session_cookie()
                    if session_token:
                        delete_session(session_token)
                    
                    # Clear session cookie
                    delete_session_cookie()
                    
                    # Clear session from query params
                    if 'session' in st.query_params:
                        del st.query_params['session']
                    
                    # Clear all session state
                    for key in list(st.session_state.keys()):
                        del st.session_state[key]
                    
                    st.rerun()
        else:
            st.error("❌ No shops available. Please contact system administrator.")

def show_combined_reports():
    """Show combined reports across shops based on admin role"""
    st.markdown("""
    <style>
    .page-background {
        background: #f8fafc;
        min-height: 100vh;
    }
    .header-card {
        background: white;
        padding: 2.5rem;
        border-radius: 12px;
        box-shadow: 0 4px 12px rgba(0, 0, 0, 0.1);
        text-align: center;
        margin: 1.5rem 0 2rem 0;
        border-top: 4px solid #10b981;
    }
    </style>
    """, unsafe_allow_html=True)
    
    col1, col2, col3 = st.columns([1, 3, 1])
    
    with col2:
        # Get user role and admin type from session  
        user_role = st.session_state.get('user_role', 'super_admin')
        is_sub_admin = st.session_state.get('is_sub_admin', False)
        
        # Determine which shops to include in reports
        if user_role == 'sub_admin' or is_sub_admin:
            # Sub admin: only Shop03 and Shop05
            shop_filter = [3, 5]
            report_scope = "Fazza Tailoring Shops (Shop03 + Shop05)"
        else:
            # Super admin: all shops
            shop_filter = None
            report_scope = "All Shops Performance Overview"
        
        # Header
        st.markdown(f"""
        <div class="header-card">
            <h1 style="color: #1f2937; font-size: 2rem; font-weight: 700; margin-bottom: 0.5rem;">📊 COMBINED REPORTS</h1>
            <h2 style="color: #10b981; font-size: 1.5rem; font-weight: 600; margin-bottom: 0.5rem;">🏢 KMA GROUP OF TAILORING SHOP</h2>
            <p style="color: #6b7280; font-size: 1rem; margin-bottom: 0;">{report_scope}</p>
        </div>
        """, unsafe_allow_html=True)
        
        # Back to shop selection button
        if st.button("🏪 Back to Shop Selection", key="back_to_shops", use_container_width=True, type="secondary"):
            st.session_state.show_combined_reports = False
            st.session_state.current_shop_id = None
            st.rerun()
        
        st.markdown("<br>", unsafe_allow_html=True)
        
        # Get combined data from shops based on role
        try:
            conn = get_db_connection()
            if not conn:
                st.error("❌ Database connection failed.")
                return
                
            cursor = conn.cursor()
            
            # Build shop filter clause
            if shop_filter:
                shop_filter_sql = f"AND shop_id IN ({','.join(map(str, shop_filter))})"
            else:
                shop_filter_sql = ""
            
            # Combined overview metrics
            st.markdown("### 📈 Overall Performance")
            col_metric1, col_metric2, col_metric3, col_metric4 = st.columns(4)
            
            # Total bookings across shops
            cursor.execute(f"""
                SELECT COUNT(*) FROM bookings 
                WHERE created_at >= CURRENT_DATE - INTERVAL '30 days'
                {shop_filter_sql}
            """)
            result = cursor.fetchone()
            total_bookings = result[0] if result else 0
            
            # Total revenue across shops
            cursor.execute(f"""
                SELECT COALESCE(SUM(total_amount), 0) FROM bookings 
                WHERE created_at >= CURRENT_DATE - INTERVAL '30 days'
                {shop_filter_sql}
            """)
            result = cursor.fetchone()
            total_revenue = result[0] if result else 0
            
            # Total orders in progress
            cursor.execute(f"""
                SELECT COUNT(*) FROM bookings 
                WHERE status IN ('booked', 'cutting', 'stitching')
                {shop_filter_sql}
            """)
            result = cursor.fetchone()
            orders_progress = result[0] if result else 0
            
            # Total completed orders
            cursor.execute(f"""
                SELECT COUNT(*) FROM bookings 
                WHERE status IN ('delivered')
                AND created_at >= CURRENT_DATE - INTERVAL '30 days'
                {shop_filter_sql}
            """)
            result = cursor.fetchone()
            completed_orders = result[0] if result else 0
            
            with col_metric1:
                st.metric("📝 Total Bookings (30d)", total_bookings)
            with col_metric2:
                st.metric("💰 Total Revenue (30d)", f"AED {total_revenue:.2f}")
            with col_metric3:
                st.metric("⏳ Orders in Progress", orders_progress)
            with col_metric4:
                st.metric("✅ Completed (30d)", completed_orders)
            
            st.markdown("<br>", unsafe_allow_html=True)
            
            # Shop-wise breakdown
            st.markdown("### 🏪 Shop-wise Performance")
            
            # Build WHERE clause for shops table
            if shop_filter:
                shop_where_sql = f"WHERE s.id IN ({','.join(map(str, shop_filter))})"
            else:
                shop_where_sql = ""
            
            cursor.execute(f"""
                SELECT s.name, s.city, s.code,
                       COUNT(b.id) as total_bookings,
                       COALESCE(SUM(b.total_amount), 0) as total_revenue,
                       COUNT(CASE WHEN b.status IN ('booked', 'cutting', 'stitching') THEN 1 END) as in_progress,
                       COUNT(CASE WHEN b.status = 'delivered' AND b.created_at >= CURRENT_DATE - INTERVAL '30 days' THEN 1 END) as completed
                FROM shops s
                LEFT JOIN bookings b ON s.id = b.shop_id AND b.created_at >= CURRENT_DATE - INTERVAL '30 days'
                {shop_where_sql}
                GROUP BY s.id, s.name, s.city, s.code
                ORDER BY s.id
            """)
            
            shop_data = cursor.fetchall()
            
            for shop_name, city, code, bookings, revenue, progress, completed in shop_data:
                with st.expander(f"🏪 {shop_name} - {city} ({code})", expanded=False):
                    col_shop1, col_shop2, col_shop3, col_shop4 = st.columns(4)
                    
                    with col_shop1:
                        st.metric("Bookings (30d)", bookings or 0)
                    with col_shop2:
                        st.metric("Revenue (30d)", f"AED {revenue:.2f}" if revenue else "AED 0.00")
                    with col_shop3:
                        st.metric("In Progress", progress or 0)
                    with col_shop4:
                        st.metric("Completed (30d)", completed or 0)
            
            cursor.close()
            conn.close()
            
        except Exception as e:
            st.error(f"❌ Error loading combined reports: {str(e)}")
    
    # Navigation back option
    st.markdown("<br><br>", unsafe_allow_html=True)
    col_nav1, col_nav2, col_nav3 = st.columns([1, 1, 1])
    with col_nav2:
        if st.button("🚪 Logout", use_container_width=True, type="secondary"):
            # Clear session
            session_token = get_session_cookie()
            if session_token:
                delete_session(session_token)
            delete_session_cookie()
            
            # Clear session state
            for key in list(st.session_state.keys()):
                del st.session_state[key]
            
            st.rerun()


def rehydrate_session():
    """Check for existing session cookie/query param and restore login state"""
    try:
        # First check if session token is already in session state (immediate login case)
        if 'session_token' in st.session_state and st.session_state.session_token:
            session_token = st.session_state.session_token
            session_data = validate_session_token(session_token)
            
            if session_data:
                return True
        
        # Clean up expired sessions first
        cleanup_expired_sessions()
        
        # Try to get session token from multiple sources (in order of reliability)
        session_token = None
        
        # 1. Check query parameters (most reliable for persistence)
        query_params = st.query_params
        if 'session' in query_params:
            session_token = query_params['session']
        
        # 2. Check cookies (fallback)
        if not session_token:
            session_token = get_session_cookie()
        
        if session_token:
            # Validate the session token
            session_data = validate_session_token(session_token)
            
            if session_data:
                # Restore session state
                st.session_state.authenticated = True
                st.session_state.username = session_data['username']
                st.session_state.user_role = session_data['role']
                st.session_state.login_attempted = True
                st.session_state.session_token = session_token
                
                # Update session access time to keep it alive
                from auth import update_session_access
                update_session_access(session_token)
                
                # Handle shop context based on user role
                if session_data['role'] == 'super_admin':
                    st.session_state.is_super_admin = True
                    st.session_state.current_shop_id = session_data.get('session_shop_id')
                elif session_data['role'] == 'sub_admin':
                    st.session_state.is_sub_admin = True
                    st.session_state.current_shop_id = session_data.get('session_shop_id')
                else:
                    # Regular user - get shop context
                    shop_id = session_data.get('session_shop_id') or session_data.get('user_shop_id')
                    if shop_id:
                        st.session_state.current_shop_id = shop_id
                        st.session_state.shop_info = get_shop_by_id(shop_id)
                
                # Add session to query params for persistence across refreshes
                if 'session' not in query_params:
                    st.query_params['session'] = session_token
                
                return True
            else:
                # Invalid token - clear query params
                if 'session' in query_params:
                    del st.query_params['session']
        
        return False
        
    except Exception as e:
        print(f"Error rehydrating session: {str(e)}")
        # Clear potentially corrupted session data
        st.session_state.authenticated = False
        st.session_state.user_role = None
        st.session_state.username = None
        st.session_state.login_attempted = False
        st.session_state.current_shop_id = None
        st.session_state.shop_info = None
        if 'session_token' in st.session_state:
            del st.session_state.session_token
        delete_session_cookie()
        return False

def main():
    # Page config already set at top level - cannot be called twice
    
    # Apply login CSS only (no sidebar CSS until after login)
    apply_login_css_only()
    
    # Initialize lightweight PWA components (Progressive Web App functionality)
    init_lightweight_pwa()  # Re-enabled with fixed MIME type issues
    
    # Initialize session state - only set once
    if 'authenticated' not in st.session_state:
        st.session_state.authenticated = False
    if 'user_role' not in st.session_state:
        st.session_state.user_role = None
    if 'username' not in st.session_state:
        st.session_state.username = None
    if 'login_attempted' not in st.session_state:
        st.session_state.login_attempted = False
    
    # Clear any page change indicators
    if 'page_changed' in st.session_state:
        del st.session_state['page_changed']
    
    # Try to rehydrate session from cookie if not already authenticated
    if not st.session_state.authenticated:
        rehydrate_session()
    
    # Authentication flow - single point of control
    if not st.session_state.authenticated:
        show_login_page()
        return  # Stop execution here if not authenticated
    else:
        show_main_app()

def show_login_page():
    # Extract URL parameters for routing
    query_params = st.query_params
    route = query_params.get('route', None)
    shop_id = query_params.get('shop', None)
    
    # Check for role-based dashboard URLs (e.g., /shop01/admin/dashboard)
    url_path = st.query_params.get('path', '')
    if url_path and '/' in url_path:
        path_parts = url_path.strip('/').split('/')
        if len(path_parts) >= 3 and path_parts[1] in ['admin', 'accounting', 'staff'] and path_parts[2] == 'dashboard':
            # Extract shop code and role from URL
            shop_code = path_parts[0]
            role = path_parts[1]
            
            # Find shop by code
            shops = get_all_shops()
            target_shop = None
            for shop in shops:
                if shop['code'].lower() == shop_code:
                    target_shop = shop
                    break
            
            if target_shop:
                st.session_state.selected_shop_id = target_shop['id']
                st.session_state.target_role = role  # Set expected role for validation
                show_shop_login_page(target_shop)
                return
            else:
                st.error(f"❌ Invalid shop code: {shop_code}. Please check the URL.")
                return
    
    # Determine the login type based on URL parameters
    if route == 'superadmin':
        # Super Admin login route - no shop context
        show_superadmin_login_page()
        return
    elif route == 'subadmin':
        # Sub Admin login route - no shop context
        show_subadmin_login_page()
        return
    elif shop_id:
        # Shop-specific login route
        try:
            shop_id_int = int(shop_id)
            shop_info = get_shop_by_id(shop_id_int)
            if shop_info:
                st.session_state.selected_shop_id = shop_id_int
                show_shop_login_page(shop_info)
                return
            else:
                st.error(f"❌ Invalid shop ID: {shop_id}. Please check the URL.")
                return
        except ValueError:
            st.error(f"❌ Invalid shop ID format: {shop_id}. Shop ID must be a number.")
            return
    else:
        # Root path - show default login selection
        show_default_login_selection()
        return

def show_superadmin_login_page():
    """Show dedicated Super Admin login page (no shop selection)"""
    # Add subtle background styling - NO CONTAINER OVERRIDES
    st.markdown("""
    <style>
    .page-background {
        background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
        min-height: 100vh;
    }
    </style>
    """, unsafe_allow_html=True)
    
    # DIRECT TOP LAYOUT - NO SPACING
    st.markdown("<div style='max-width: 600px; margin: 0 auto;'>", unsafe_allow_html=True)
    
    # Super Admin branding - RESTORE ORIGINAL SIZE
    st.markdown("""
    <div style="background: white; padding: 2rem; border-radius: 12px; box-shadow: 0 10px 25px rgba(0, 0, 0, 0.15); text-align: center; margin: 0;">
        <h1 style="color: #1f2937; font-size: 1.875rem; font-weight: 700; margin-bottom: 0.5rem;">🏢 KMA GROUP OF TAILORING SHOP</h1>
        <h2 style="color: #e74c3c; font-size: 1.5rem; font-weight: 600; margin-bottom: 0.5rem;">👑 SUPER ADMIN PORTAL</h2>
        <p style="color: #6b7280; font-size: 1rem; margin-bottom: 2rem;">Centralized Management Access</p>
    </div>
    """, unsafe_allow_html=True)
    
    # Only show login form if not in process of logging in
    if not st.session_state.get('login_in_progress', False):
        # Super Admin login form
        with st.form("superadmin_login_form", clear_on_submit=False):
            st.markdown("### 👑 Super Admin Access")
            
            username = st.text_input(
                label="👤 Username",
                placeholder="Enter Super Admin username",
                key="superadmin_login_username",
                help="Enter your Super Admin username"
            )
            
            password = st.text_input(
                label="🔒 Password",
                type="password",
                placeholder="Enter Super Admin password",
                key="superadmin_login_password",
                help="Enter your Super Admin password"
            )
            
            login_button = st.form_submit_button("👑 Access Admin Portal", type="primary", use_container_width=True)
            
            if login_button:
                if username and password:
                    st.session_state.login_in_progress = True
                    
                    with st.spinner("🔐 Verifying Super Admin credentials..."):
                        # Authenticate only super admin (no shop filter)
                        user_data = authenticate_superadmin_only(username, password)
                            
                        if user_data and user_data['role'] in ['super_admin', 'admin', 'accountant']:
                            try:
                                # Create session for super admin (no shop context initially)
                                session_token = create_session(username, None, expires_in_days=30)
                                
                                if session_token:
                                    # Set session cookie
                                    set_session_cookie(session_token, expires_days=30)
                                    
                                    # Add session to query params for persistent login
                                    st.query_params['session'] = session_token
                                    
                                    # Set authentication state FIRST
                                    st.session_state.authenticated = True
                                    st.session_state.user_role = user_data['role']
                                    st.session_state.username = username
                                    st.session_state.login_attempted = True
                                    st.session_state.is_super_admin = (user_data['role'] == 'super_admin')
                                    st.session_state.current_shop_id = None
                                    
                                    # Store session token in session state for immediate access
                                    st.session_state.session_token = session_token
                                    
                                    # Clear login progress flag
                                    if 'login_in_progress' in st.session_state:
                                        del st.session_state['login_in_progress']
                                    
                                    st.success("✅ Super Admin login successful! Welcome to the Admin Portal.")
                                    
                                    # Rerun to show authenticated interface immediately
                                    st.rerun()
                                else:
                                    st.session_state.login_in_progress = False
                                    st.error("❌ Failed to create secure session. Please try again.")
                                    
                            except Exception as e:
                                st.session_state.login_in_progress = False
                                st.error(f"❌ Authentication error: {str(e)}")
                        else:
                            st.session_state.login_in_progress = False
                            st.error("❌ Access denied. Invalid Super Admin credentials.")
                else:
                    st.error("⚠️ Please enter both username and password to continue")
    else:
        # Show loading state
        st.info("🔐 Processing Super Admin login...")
        st.spinner("Authenticating Super Admin credentials...")
        
    # Footer
    st.markdown("""
    <div style="text-align: center; margin-top: 2rem; padding: 1rem; color: #6b7280; font-size: 0.875rem;">
        <p>© 2025 KMA GROUP OF TAILORING SHOP • Super Admin Portal</p>
        <p style="font-size: 0.75rem; margin-top: 0.5rem;">Secure • Centralized • Professional</p>
    </div>
    """, unsafe_allow_html=True)
    
    # Close the container div
    st.markdown("</div>", unsafe_allow_html=True)

def show_subadmin_login_page():
    """Show dedicated Sub Admin login page (no shop selection)"""
    # Add subtle background styling - NO CONTAINER OVERRIDES
    st.markdown("""
    <style>
    .page-background {
        background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
        min-height: 100vh;
    }
    </style>
    """, unsafe_allow_html=True)
    
    # DIRECT TOP LAYOUT - NO SPACING
    st.markdown("<div style='max-width: 600px; margin: 0 auto;'>", unsafe_allow_html=True)
    
    # Sub Admin branding - RESTORE ORIGINAL SIZE
    st.markdown("""
    <div style="background: white; padding: 2rem; border-radius: 12px; box-shadow: 0 10px 25px rgba(0, 0, 0, 0.15); text-align: center; margin: 0;">
        <h1 style="color: #1f2937; font-size: 1.875rem; font-weight: 700; margin-bottom: 0.5rem;">🏢 KMA GROUP OF TAILORING SHOP</h1>
        <h2 style="color: #e74c3c; font-size: 1.5rem; font-weight: 600; margin-bottom: 0.5rem;">👨‍💼 SUB ADMIN PORTAL</h2>
        <p style="color: #6b7280; font-size: 1rem; margin-bottom: 2rem;">Access Fazza Tailoring Shops (Shop03 & Shop05)</p>
    </div>
    """, unsafe_allow_html=True)
    
    # Only show login form if not in process of logging in
    if not st.session_state.get('login_in_progress', False):
        # Sub Admin login form
        with st.form("subadmin_login_form", clear_on_submit=False):
            st.markdown("### 👨‍💼 Sub Admin Access")
            
            username = st.text_input(
                label="👤 Username",
                placeholder="Enter Sub Admin username",
                key="subadmin_login_username",
                help="Enter your Sub Admin username"
            )
            
            password = st.text_input(
                label="🔒 Password",
                type="password",
                placeholder="Enter Sub Admin password",
                key="subadmin_login_password",
                help="Enter your Sub Admin password"
            )
            
            login_button = st.form_submit_button("👨‍💼 Access Admin Portal", type="primary", use_container_width=True)
            
            if login_button:
                if username and password:
                    st.session_state.login_in_progress = True
                    
                    with st.spinner("🔐 Verifying Sub Admin credentials..."):
                        # Authenticate only sub admin (no shop filter)
                        user_data = authenticate_superadmin_only(username, password)
                            
                        if user_data and user_data['role'] in ['sub_admin', 'admin', 'accountant']:
                            try:
                                # Create session for sub admin (no shop context initially)
                                session_token = create_session(username, None, expires_in_days=30)
                                
                                if session_token:
                                    # Set session cookie
                                    set_session_cookie(session_token, expires_days=30)
                                    
                                    # Add session to query params for persistent login
                                    st.query_params['session'] = session_token
                                    
                                    # Set authentication state FIRST
                                    st.session_state.authenticated = True
                                    st.session_state.user_role = user_data['role']
                                    st.session_state.username = username
                                    st.session_state.login_attempted = True
                                    st.session_state.is_sub_admin = (user_data['role'] == 'sub_admin')
                                    st.session_state.current_shop_id = None
                                    
                                    # Store session token in session state for immediate access
                                    st.session_state.session_token = session_token
                                    
                                    # Clear login progress flag
                                    if 'login_in_progress' in st.session_state:
                                        del st.session_state['login_in_progress']
                                    
                                    st.success("✅ Sub Admin login successful! Welcome to the Admin Portal.")
                                    
                                    # Rerun to show authenticated interface immediately
                                    st.rerun()
                                else:
                                    st.session_state.login_in_progress = False
                                    st.error("❌ Failed to create secure session. Please try again.")
                                    
                            except Exception as e:
                                st.session_state.login_in_progress = False
                                st.error(f"❌ Authentication error: {str(e)}")
                        else:
                            st.session_state.login_in_progress = False
                            st.error("❌ Access denied. Invalid Sub Admin credentials.")
                else:
                    st.error("⚠️ Please enter both username and password to continue")
    else:
        # Show loading state
        st.info("🔐 Processing Sub Admin login...")
        st.spinner("Authenticating Sub Admin credentials...")
        
    # Footer
    st.markdown("""
    <div style="text-align: center; margin-top: 2rem; padding: 1rem; color: #6b7280; font-size: 0.875rem;">
        <p>© 2025 KMA GROUP OF TAILORING SHOP • Sub Admin Portal</p>
        <p style="font-size: 0.75rem; margin-top: 0.5rem;">Secure • Centralized • Professional</p>
    </div>
    """, unsafe_allow_html=True)
    
    # Close the container div
    st.markdown("</div>", unsafe_allow_html=True)

def show_shop_login_page(shop_info):
    """Show shop-specific login page (excluding super admin)"""
    shop_name = shop_info['name']
    shop_city = shop_info['city']
    shop_code = shop_info['code']
    
    # Add background styling - NO CONTAINER OVERRIDES
    st.markdown("""
    <style>
    .page-background {
        background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
        min-height: 100vh;
    }
    </style>
    """, unsafe_allow_html=True)
    
    # DIRECT TOP LAYOUT - Eliminate all top spacing
    st.markdown("<div style='max-width: 600px; margin: 0 auto; padding-top: 0; margin-top: 0;'>", unsafe_allow_html=True)
    
    # Shop-specific branding
    st.markdown(f"""
    <div style="background: white; padding: 2rem; border-radius: 12px; box-shadow: 0 10px 25px rgba(0, 0, 0, 0.15); text-align: center; margin: 0;">
        <h1 style="color: #1f2937; font-size: 1.875rem; font-weight: 700; margin-bottom: 0.5rem;">🏪 {shop_name}</h1>
        <p style="color: #6b7280; font-size: 1rem; margin-bottom: 0.5rem;">📍 {shop_city} • {shop_code}</p>
        <p style="color: #6b7280; font-size: 1rem; margin-bottom: 2rem;">Professional Tailoring Management System</p>
    </div>
    """, unsafe_allow_html=True)
    
    # Only show login form if not in process of logging in
    if not st.session_state.get('login_in_progress', False):
        # Shop login form
        with st.form("shop_login_form", clear_on_submit=False):
            st.markdown("### 🔐 Shop Access (Staff Only)")
            
            username = st.text_input(
                label="👤 Username",
                placeholder="Enter your username",
                key="shop_login_username",
                help="Enter your username to access the system"
            )
            
            password = st.text_input(
                label="🔒 Password",
                type="password",
                placeholder="Enter your password",
                key="shop_login_password",
                help="Enter your password to authenticate"
            )
            
            login_button = st.form_submit_button("🚀 Sign In to Shop", type="primary", use_container_width=True)
            
            if login_button:
                if username and password:
                    st.session_state.login_in_progress = True
                    
                    with st.spinner("🔐 Verifying credentials..."):
                        # Authenticate shop user (exclude super admin)
                        selected_shop_id = st.session_state.get('selected_shop_id')
                        user_data = authenticate_shop_user_only(username, password, selected_shop_id)
                            
                        if user_data:
                            # RESTRICT: Only allow staff role for shop login
                            # Admin and Accountant must use Super Admin or Sub Admin portals
                            if user_data['role'] in ['admin', 'accountant']:
                                st.session_state.login_in_progress = False
                                st.error("❌ Access denied. Admin and Accountant roles must use Super Admin or Sub Admin portals. Only Staff can access shops directly.")
                                return
                            
                            # Check if role matches expected role (for direct URL access)
                            target_role = st.session_state.get('target_role')
                            if target_role and user_data['role'] != target_role:
                                st.session_state.login_in_progress = False
                                st.error(f"❌ Access denied. This URL is for {target_role} users only.")
                                return
                            
                            try:
                                # Create session with shop context
                                session_token = create_session(username, selected_shop_id, expires_in_days=30)
                                    
                                if session_token:
                                    # Set session cookie
                                    set_session_cookie(session_token, expires_days=30)
                                    
                                    # Add session to query params for persistent login
                                    st.query_params['session'] = session_token
                                    
                                    # Set authentication state
                                    st.session_state.authenticated = True
                                    st.session_state.user_role = user_data['role']
                                    st.session_state.username = username
                                    st.session_state.login_attempted = True
                                    st.session_state.current_shop_id = selected_shop_id
                                    st.session_state.shop_info = shop_info
                                    
                                    # Clear login progress flag and target role
                                    if 'login_in_progress' in st.session_state:
                                        del st.session_state['login_in_progress']
                                    if 'target_role' in st.session_state:
                                        del st.session_state['target_role']
                                    
                                    # All users go directly to main dashboard after login
                                    user_role = user_data['role']
                                    st.session_state.current_page = 'dashboard'
                                    
                                    st.success(f"✅ Welcome to {shop_name}! Redirecting to dashboard...")
                                    st.rerun()
                                else:
                                    st.session_state.login_in_progress = False
                                    st.error("❌ Failed to create secure session. Please try again.")
                                    
                            except Exception as e:
                                st.session_state.login_in_progress = False
                                st.error(f"❌ Authentication error: {str(e)}")
                        else:
                            st.session_state.login_in_progress = False
                            st.error("❌ Invalid username or password. Please try again.")
                else:
                    st.error("⚠️ Please enter both username and password to continue")
    else:
        # Show loading state
        st.info("🔐 Processing your login...")
        st.spinner("Authenticating credentials...")
        
        # Footer
        st.markdown("""
        <div style="text-align: center; margin-top: 2rem; padding: 1rem; color: #6b7280; font-size: 0.875rem;">
            <p>© 2025 KMA GROUP OF TAILORING SHOP • Professional Tailoring Management System</p>
            <p style="font-size: 0.75rem; margin-top: 0.5rem;">Secure • Reliable • Professional</p>
        </div>
        """, unsafe_allow_html=True)

def show_default_login_selection():
    """Show default login selection for root path"""
    # Add background styling - NO CONTAINER OVERRIDES
    st.markdown("""
    <style>
    .page-background {
        background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
        min-height: 100vh;
    }
    </style>
    """, unsafe_allow_html=True)
    
    # DIRECT TOP LAYOUT - Eliminate all top spacing
    st.markdown("<div style='max-width: 600px; margin: 0 auto; padding-top: 0; margin-top: 0;'>", unsafe_allow_html=True)
    
    # Main branding
    st.markdown("""
    <div style="background: white; padding: 2rem; border-radius: 12px; box-shadow: 0 10px 25px rgba(0, 0, 0, 0.15); text-align: center; margin: 0;">
        <h1 style="color: #1f2937; font-size: 1.875rem; font-weight: 700; margin-bottom: 0.5rem;">🏢 KMA GROUP OF TAILORING SHOP</h1>
        <p style="color: #6b7280; font-size: 1rem; margin-bottom: 2rem;">Professional Tailoring Management System</p>
    </div>
    """, unsafe_allow_html=True)
    
    # Access options
    st.markdown("### 🔐 Select Access Type")
    
    # Super Admin Access
    if st.button("👑 Super Admin Portal", key="access_superadmin", use_container_width=True, type="primary"):
        # Redirect to super admin route
        st.query_params.route = "superadmin"
        st.rerun()
    
    st.markdown("<br>", unsafe_allow_html=True)
    
    # Sub Admin Access
    if st.button("👨‍💼 Sub Admin Portal", key="access_subadmin", use_container_width=True, type="primary"):
        # Redirect to sub admin route
        st.query_params.route = "subadmin"
        st.rerun()
    
    st.markdown("<br>", unsafe_allow_html=True)
    st.markdown("### 🏪 Shop Access")
    st.info("🔗 Select your shop to access the system:")
    
    # Show available shops
    shops = get_all_shops()
    for shop in shops:
        shop_url = f"/?shop={shop['id']}"
        if st.button(f"{shop['name']} - {shop['city']}", key=f"access_shop_{shop['id']}", use_container_width=True):
            # Redirect to shop route
            st.query_params.shop = str(shop['id'])
            st.rerun()
    
    # Footer
    st.markdown("""
    <div style="text-align: center; margin-top: 2rem; padding: 1rem; color: #6b7280; font-size: 0.875rem;">
        <p>© 2025 KMA GROUP OF TAILORING SHOP • Professional Management System</p>
        <p style="font-size: 0.75rem; margin-top: 0.5rem;">Secure • Reliable • Professional</p>
    </div>
    """, unsafe_allow_html=True)
    
    # Close the container div
    st.markdown("</div>", unsafe_allow_html=True)

def show_main_app():
    # Check if super admin or sub admin needs shop selection or is viewing combined reports
    if st.session_state.get('is_super_admin', False) or st.session_state.get('is_sub_admin', False):
        if st.session_state.get('show_combined_reports', False):
            show_combined_reports()
            return
        elif not st.session_state.get('current_shop_id'):
            show_shop_selection_screen()
            return
    
    # Handle admin/accountant who logged in through Super Admin or Sub Admin portal
    # They need to be routed to their assigned shop
    user_role = st.session_state.get('user_role', '').lower()
    if user_role in ['admin', 'accountant'] and not st.session_state.get('current_shop_id'):
        # Get the user's assigned shop from database
        from database import execute_query
        username = st.session_state.get('username')
        if username:
            result = execute_query(
                "SELECT shop_id FROM users WHERE username = %s",
                [username]
            )
            if result and len(result) > 0 and result[0].get('shop_id'):
                shop_id = result[0]['shop_id']
                # Set shop context
                st.session_state.current_shop_id = shop_id
                # Get shop info
                from utils.shops import get_shop_by_id
                shop_info = get_shop_by_id(shop_id)
                if shop_info:
                    st.session_state.shop_info = shop_info
                    # Update session in database
                    session_token = get_session_cookie()
                    if session_token:
                        from auth import update_session_shop_context
                        update_session_shop_context(session_token, shop_id)
                    st.rerun()
            else:
                st.error("❌ Error: Admin/Accountant user must be assigned to a shop. Please contact Super Admin.")
                st.stop()
        else:
            st.error("❌ Session error. Please login again.")
            st.stop()
    
    # Apply authenticated CSS with sidebar navigation
    apply_authenticated_css()
    
    # Initialize current page if not set
    if 'current_page' not in st.session_state:
        st.session_state.current_page = 'dashboard'
    
    # Create professional branded navigation (without aggressive DOM manipulation)
    create_clean_professional_navigation()
    
    # Display content based on current page
    current_page = st.session_state.current_page
    
    if current_page == 'dashboard':
        show_dashboard_content()
    elif current_page == 'accounting_dashboard':
        show_accounting_dashboard()
    elif current_page == 'staff_dashboard':
        show_staff_dashboard()
    elif current_page == 'booking':
        show_booking_page()
    elif current_page == 'cutting':
        show_cutting_page()
    elif current_page == 'stitching':
        show_stitching_page()
    elif current_page == 'delivery':
        show_delivery_page()
    elif current_page == 'reports':
        show_reports_page()
    elif current_page == 'accounting':
        show_accounting_page()
    elif current_page == 'customer_management':
        show_customer_management_page()
    elif current_page == 'customers':
        show_customers_page()
    elif current_page == 'day_book':
        show_day_book_page()
    elif current_page == 'inhouse_sales':
        show_inhouse_sales_page()
    elif current_page == 'admin':
        show_admin_page()
    elif current_page == 'user_management':
        show_user_management_page()
    elif current_page == 'shop_user_management':
        show_shop_user_management_page()
    else:
        show_dashboard_content()

def create_sidebar_user_info_with_role_logic(username, role):
    """
    Create sidebar user information display with role-based clickability.
    
    Args:
        username: Current username
        role: User role
    """
    is_super_admin = st.session_state.get('is_super_admin', False)
    current_shop_id = st.session_state.get('current_shop_id')
    
    # Role-specific styling and clickability
    if role.lower() == 'super_admin' and is_super_admin and current_shop_id:
        # Super Admin inside a shop - clickable to access User Management
        username_html = f'<p style="margin: 0; font-weight: 500; color: #e74c3c; cursor: pointer;" title="Click to manage users for this shop" onclick="window.parent.postMessage({{type: \'superadmin_profile_click\'}}, \'*\')">{username}</p>'
        role_icon = "👑"
        role_color = "#e74c3c"
    elif role.lower() == 'admin':
        # Admin names can be clickable (for future profile access)
        username_html = f'<p style="margin: 0; font-weight: 500; color: var(--kma-primary); cursor: pointer;" title="Admin Profile">{username}</p>'
        role_icon = "👑"
        role_color = "#e74c3c"
    elif role.lower() == 'accountant':
        # Accountant names are non-clickable
        username_html = f'<p style="margin: 0; font-weight: 500; color: var(--kma-primary); cursor: default;">{username}</p>'
        role_icon = "💼"
        role_color = "#3498db"
    else:
        # Staff names are non-clickable
        username_html = f'<p style="margin: 0; font-weight: 500; color: var(--kma-primary); cursor: default;">{username}</p>'
        role_icon = "👤"
        role_color = "#2ecc71"
    
    # Handle Super Admin display
    if role.lower() == 'super_admin':
        role_display = "Super Admin"
        role_icon = "👑"
        role_color = "#e74c3c"
    else:
        role_display = role.title()
    
    return f"""
    <div style="background: var(--kma-light); border-radius: 6px; padding: 0.75rem; margin: 0.5rem 0; border-left: 3px solid {role_color};">
        {username_html}
        <p style="margin: 0.25rem 0 0 0; font-size: 0.875rem; color: var(--text-secondary);">{role_icon} {role_display}</p>
    </div>
    """

def create_clean_professional_navigation():
    """Create clean professional navigation with super admin context support"""
    
    # Check if super admin/sub admin and current shop context
    is_super_admin = st.session_state.get('is_super_admin', False)
    is_sub_admin = st.session_state.get('is_sub_admin', False)
    current_shop_id = st.session_state.get('current_shop_id')
    shop_info = st.session_state.get('shop_info')
    
    # Brand header with context
    if (is_super_admin or is_sub_admin) and current_shop_id and shop_info:
        # Super/Sub admin inside a specific shop
        admin_title = "👑 SUPER ADMIN" if is_super_admin else "👨‍💼 SUB ADMIN"
        st.sidebar.markdown(f"""
        <div style="text-align: center; padding: 1.5rem 0 1rem 0; border-bottom: 1px solid #e5e7eb;">
            <h1 style="color: #1f2937; margin: 0; font-size: 1.25rem; font-weight: 700; line-height: 1.2;">
                🏢 KMA GROUP<br>{admin_title}
            </h1>
            <div style="background: #10b981; color: white; padding: 0.5rem; border-radius: 6px; margin: 0.75rem 0;">
                <p style="margin: 0; font-size: 0.9rem; font-weight: 600;">📍 {shop_info['name']}</p>
                <p style="margin: 0; font-size: 0.8rem; opacity: 0.9;">{shop_info['city']} • {shop_info['code']}</p>
            </div>
        </div>
        """, unsafe_allow_html=True)
        
        # Exit Shop button for super/sub admin
        if st.sidebar.button("🚪 Exit Shop", key="exit_shop", use_container_width=True, type="secondary"):
            # Clear shop context but keep admin status
            st.session_state.current_shop_id = None
            st.session_state.shop_info = None
            st.session_state.show_combined_reports = False
            
            # Update session in database to remove shop context
            session_token = get_session_cookie()
            if session_token:
                update_session_shop_context(session_token, None)
            
            st.rerun()
            
        st.sidebar.markdown("<br>", unsafe_allow_html=True)
        
        st.sidebar.markdown("<br>", unsafe_allow_html=True)
        
    elif is_super_admin or is_sub_admin:
        # Super/Sub admin at shop selection level
        admin_title = "👑 SUPER ADMIN" if is_super_admin else "👨‍💼 SUB ADMIN"
        shop_mode = "Shop Selection Mode" if is_super_admin else "Fazza Shops Mode"
        st.sidebar.markdown(f"""
        <div style="text-align: center; padding: 1.5rem 0 2rem 0; border-bottom: 1px solid #e5e7eb;">
            <h1 style="color: #1f2937; margin: 0; font-size: 1.25rem; font-weight: 700; line-height: 1.2;">
                🏢 KMA GROUP<br>{admin_title}
            </h1>
            <p style="color: #6b7280; margin: 0.5rem 0 0 0; font-size: 0.9rem; font-weight: 400;">
                {shop_mode}
            </p>
        </div>
        """, unsafe_allow_html=True)
        
        # User Management button for Super Admin
        st.sidebar.markdown("""
        <div style="padding: 1rem 0 0.5rem 0;">
            <h3 style="color: #374151; font-size: 0.875rem; font-weight: 600; text-transform: uppercase; letter-spacing: 0.05em; margin: 0;">
                SUPER ADMIN TOOLS
            </h3>
        </div>
        """, unsafe_allow_html=True)
        
        if st.sidebar.button("👥 User Management", key="nav_user_management", use_container_width=True):
            st.session_state.current_page = "user_management"
            st.rerun()
        
        st.sidebar.markdown("<br>", unsafe_allow_html=True)
    else:
        # Regular user header - shop specific branding
        current_shop_id = st.session_state.get('current_shop_id')
        
        # Determine shop branding based on shop ID
        if current_shop_id in [1, 2, 4]:
            # Al Maqas shops (Shop1, Shop2, Shop4)
            shop_brand_line1 = "AL MAQAS AL MALAKI"
            shop_brand_line2 = "TAILORING SHOP"
        elif current_shop_id in [3, 5]:
            # Fazza shops (Shop3, Shop5)
            shop_brand_line1 = "FAZZA"
            shop_brand_line2 = "TAILORING SHOP"
        else:
            # Default fallback
            shop_brand_line1 = "KMA GROUP OF"
            shop_brand_line2 = "TAILORING SHOP"
        
        st.sidebar.markdown(f"""
        <div style="text-align: center; padding: 1.5rem 0 2rem 0; border-bottom: 1px solid #e5e7eb;">
            <h1 style="color: #1f2937; margin: 0; font-size: 1.5rem; font-weight: 700; line-height: 1.2;">
                {shop_brand_line1}<br>{shop_brand_line2}
            </h1>
            <p style="color: #6b7280; margin: 0.5rem 0 0 0; font-size: 1rem; font-weight: 400;">
                Management System
            </p>
        </div>
        """, unsafe_allow_html=True)
    
    # Dashboard
    if st.sidebar.button("🏠 Dashboard", key="nav_dashboard", use_container_width=True):
        st.session_state.current_page = "dashboard"
        st.rerun()
    
    st.sidebar.markdown("<br>", unsafe_allow_html=True)
    
    # CORE OPERATIONS Section
    st.sidebar.markdown("""
    <div style="padding: 1rem 0 0.5rem 0;">
        <h3 style="color: #374151; font-size: 0.875rem; font-weight: 600; text-transform: uppercase; letter-spacing: 0.05em; margin: 0;">
            CORE OPERATIONS
        </h3>
    </div>
    """, unsafe_allow_html=True)
    
    if st.sidebar.button("📝 Booking", key="nav_booking", use_container_width=True):
        st.session_state.current_page = "booking"
        st.rerun()
    
    if st.sidebar.button("✂️ Cutting", key="nav_cutting", use_container_width=True):
        st.session_state.current_page = "cutting"
        st.rerun()
    
    if st.sidebar.button("🪡 Stitching", key="nav_stitching", use_container_width=True):
        st.session_state.current_page = "stitching"
        st.rerun()
    
    if st.sidebar.button("📦 Delivery", key="nav_delivery", use_container_width=True):
        st.session_state.current_page = "delivery"
        st.rerun()
    
    if st.sidebar.button("👥 Customer Management", key="nav_customers", use_container_width=True):
        st.session_state.current_page = "customers"
        st.rerun()
    
    if st.sidebar.button("📒 Day Book", key="nav_day_book", use_container_width=True):
        st.session_state.current_page = "day_book"
        st.rerun()
    
    if st.sidebar.button("🏪 In-House Sales & Services", key="nav_inhouse_sales", use_container_width=True):
        st.session_state.current_page = "inhouse_sales"
        st.rerun()
    
    st.sidebar.markdown("<br>", unsafe_allow_html=True)
    
    # REPORTING & ANALYTICS Section (Admin, Accountant, Super Admin, and Sub Admin)
    user_role = st.session_state.get('user_role', 'staff').lower()
    is_super_admin = st.session_state.get('is_super_admin', False)
    is_sub_admin = st.session_state.get('is_sub_admin', False)
    if user_role in ['admin', 'accountant'] or is_super_admin or is_sub_admin:
        st.sidebar.markdown("""
        <div style="padding: 1rem 0 0.5rem 0;">
            <h3 style="color: #374151; font-size: 0.875rem; font-weight: 600; text-transform: uppercase; letter-spacing: 0.05em; margin: 0;">
                REPORTING & ANALYTICS
            </h3>
        </div>
        """, unsafe_allow_html=True)
        
        if st.sidebar.button("📊 Reports", key="nav_reports", use_container_width=True):
            st.session_state.current_page = "reports"
            st.rerun()
        
        if st.sidebar.button("💰 Accounting", key="nav_accounting", use_container_width=True):
            st.session_state.current_page = "accounting"
            st.rerun()
        
        st.sidebar.markdown("<br>", unsafe_allow_html=True)
    
    # FAZZA Section - Show for admin, accountant, super_admin, and sub_admin
    user_role = st.session_state.get('user_role', 'staff').lower()
    is_super_admin = st.session_state.get('is_super_admin', False)
    is_sub_admin = st.session_state.get('is_sub_admin', False)
    if user_role in ['admin', 'accountant'] or is_super_admin or is_sub_admin:
        st.sidebar.markdown("""
        <div style="padding: 1rem 0 0.5rem 0;">
            <h3 style="color: #374151; font-size: 0.875rem; font-weight: 600; text-transform: uppercase; letter-spacing: 0.05em; margin: 0;">
                KMA
            </h3>
        </div>
        """, unsafe_allow_html=True)
        
        # Only show Admin button for admin users, not accountant users
        if user_role == 'admin':
            if st.sidebar.button("⚙️ Admin", key="nav_admin", use_container_width=True):
                st.session_state.current_page = "admin"
                st.rerun()
        
        st.sidebar.markdown("<br>", unsafe_allow_html=True)
    
    # User information display
    st.sidebar.markdown("<br>", unsafe_allow_html=True)
    current_username = st.session_state.get('username', 'Unknown')
    current_role = st.session_state.get('user_role', 'staff')
    is_super_admin = st.session_state.get('is_super_admin', False)
    current_shop_id = st.session_state.get('current_shop_id')
    
    # Special handling for Super Admin inside a shop - make profile clickable for User Management
    if current_role.lower() == 'super_admin' and is_super_admin and current_shop_id:
        # Create clickable Super Admin profile that goes to User Management
        profile_html = f"""
        <div style="background: var(--kma-light); border-radius: 6px; padding: 0.75rem; margin: 0.5rem 0; border-left: 3px solid #e74c3c;">
            <p style="margin: 0; font-weight: 500; color: #e74c3c;">Click profile to manage users ⬇</p>
            <p style="margin: 0.25rem 0 0 0; font-size: 0.875rem; color: var(--text-secondary);">👑 Super Admin</p>
        </div>
        """
        st.sidebar.markdown(profile_html, unsafe_allow_html=True)
        
        # Clickable profile button for Super Admin
        if st.sidebar.button(f"👑 {current_username}", key="superadmin_profile", use_container_width=True, type="primary"):
            st.session_state.current_page = "shop_user_management"
            st.rerun()
    else:
        # Regular user info display
        user_info_html = create_sidebar_user_info_with_role_logic(current_username, current_role)
        st.sidebar.markdown(user_info_html, unsafe_allow_html=True)
    
    # Logout button at bottom
    st.sidebar.markdown("<br>", unsafe_allow_html=True)
    if st.sidebar.button("🚪 Logout", key="nav_logout", use_container_width=True, type="secondary"):
        handle_logout()

def create_professional_home_menu():
    """Create the professional Home page menu matching the user's screenshot design"""
    
    # Professional header
    st.markdown("""
    <div style="text-align: center; padding: 2rem 0 3rem 0;">
        <h1 style="color: #1f2937; margin: 0; font-size: 1.75rem; font-weight: 600;">
            KMA GROUP OF TAILORING SHOP
        </h1>
        <p style="color: #6b7280; margin: 0.5rem 0 0 0; font-size: 1rem;">
            Management System
        </p>
    </div>
    """, unsafe_allow_html=True)
    
    # Dashboard
    col1, col2, col3 = st.columns([1, 2, 1])
    with col2:
        st.page_link("app.py", label="Dashboard", use_container_width=True)
    
    st.markdown("<br>", unsafe_allow_html=True)
    
    # CORE OPERATIONS
    st.markdown("""
    <div style="margin: 2rem 0 1rem 0;">
        <h3 style="color: #374151; font-size: 0.875rem; font-weight: 600; text-transform: uppercase; letter-spacing: 0.05em; margin: 0;">
            CORE OPERATIONS
        </h3>
    </div>
    """, unsafe_allow_html=True)
    
    col1, col2, col3 = st.columns([1, 2, 1])
    with col2:
        st.page_link("pages/1_booking.py", label="Booking", use_container_width=True)
        st.page_link("pages/2_cutting.py", label="Cutting", use_container_width=True)
        st.page_link("pages/3_stitching.py", label="Stitching", use_container_width=True)
        st.page_link("pages/4_delivery.py", label="Delivery", use_container_width=True)
    
    st.markdown("<br>", unsafe_allow_html=True)
    
    # REPORTING & ANALYTICS
    st.markdown("""
    <div style="margin: 2rem 0 1rem 0;">
        <h3 style="color: #374151; font-size: 0.875rem; font-weight: 600; text-transform: uppercase; letter-spacing: 0.05em; margin: 0;">
            REPORTING & ANALYTICS
        </h3>
    </div>
    """, unsafe_allow_html=True)
    
    col1, col2, col3 = st.columns([1, 2, 1])
    with col2:
        st.page_link("pages/5_reports.py", label="Reports", use_container_width=True)
        st.page_link("pages/6_accounting.py", label="Accounting", use_container_width=True)
        if st.button("Customer Management", key="customer_mgmt", use_container_width=True):
            st.session_state.current_page = "customer_management"
    
    st.markdown("<br>", unsafe_allow_html=True)
    
    # FAZZA
    st.markdown("""
    <div style="margin: 2rem 0 1rem 0;">
        <h3 style="color: #374151; font-size: 0.875rem; font-weight: 600; text-transform: uppercase; letter-spacing: 0.05em; margin: 0;">
            KMA
        </h3>
    </div>
    """, unsafe_allow_html=True)
    
    st.markdown("""
    <div style="margin: 1rem 0;">
        <p style="color: #6b7280; margin: 0;">Admin</p>
    </div>
    """, unsafe_allow_html=True)
    
    col1, col2, col3 = st.columns([1, 2, 1])
    with col2:
        st.page_link("pages/8_admin.py", label="Admin", use_container_width=True)
    
    st.markdown("<br><br>", unsafe_allow_html=True)
    
    # Logout
    col1, col2, col3 = st.columns([1, 2, 1])
    with col2:
        if st.button("Logout", key="home_logout", use_container_width=True):
            handle_logout()

def handle_logout():
    """Handle user logout with proper cleanup."""
    try:
        # Store user role before clearing session (for proper redirect)
        user_role = st.session_state.get('user_role')
        shop_id = st.session_state.get('current_shop_id')
        
        # Get session token and delete from database
        session_token = get_session_cookie()
        if session_token:
            delete_session(session_token)
        
        # Clear session cookie
        delete_session_cookie()
        
        # Clear all session state
        keys_to_clear = list(st.session_state.keys())
        for key in keys_to_clear:
            del st.session_state[key]
        
        # Redirect based on user role
        if user_role == 'super_admin':
            st.query_params.clear()
            st.query_params["route"] = "superadmin"
        elif user_role == 'sub_admin':
            st.query_params.clear()
            st.query_params["route"] = "subadmin"
        elif shop_id:
            st.query_params.clear()
            st.query_params["shop_id"] = str(shop_id)
        else:
            st.query_params.clear()
        
        st.rerun()
        
    except Exception as e:
        print(f"Error during logout: {str(e)}")
        # Force clear session even if there's an error
        delete_session_cookie()
        keys_to_clear = list(st.session_state.keys())
        for key in keys_to_clear:
            del st.session_state[key]
        st.query_params.clear()
        st.rerun()
    
    # Main content area - called after sidebar setup
    show_dashboard_content()

def show_admin_dashboard():
    """Admin-specific dashboard with full access"""
    username = st.session_state.get('username', 'Admin')
    shop_info = st.session_state.get('shop_info')
    shop_name = shop_info['name'] if shop_info else "Shop"
    current_time = datetime.now().strftime("%B %d, %Y")
    
    # Header
    st.markdown(f"""
    <div style="padding: 1.5rem 0 2rem 0;">
        <h1 style="color: var(--kma-primary); margin: 0 0 0.5rem 0; font-size: 2.25rem; font-weight: 700;">Admin Dashboard 👑</h1>
        <p style="color: var(--text-secondary); margin: 0; font-size: 1.1rem;">Welcome {username} • {current_time} • {shop_name}</p>
    </div>
    """, unsafe_allow_html=True)
    
    # Admin metrics
    col1, col2, col3, col4 = st.columns(4)
    with col1:
        create_metric_card("Total Orders", "156", "+12 this week", "normal")
    with col2:
        create_metric_card("Revenue", "AED 15,240", "+8.2%", "normal")
    with col3:
        create_metric_card("Staff Active", "8", "All online", "normal")
    with col4:
        create_metric_card("Pending Tasks", "23", "-5 today", "inverse")
    
    # Admin quick actions
    st.markdown("### Quick Actions")
    col1, col2, col3 = st.columns(3)
    
    with col1:
        if st.button("📊 View Reports", use_container_width=True):
            st.session_state.current_page = "reports"
            st.rerun()
    
    with col2:
        if st.button("👥 Manage Staff", use_container_width=True):
            st.session_state.current_page = "admin"
            st.rerun()
    
    with col3:
        if st.button("💰 View Accounting", use_container_width=True):
            st.session_state.current_page = "accounting"
            st.rerun()

def show_accounting_dashboard():
    """Accounting-specific dashboard focused on financial data"""
    username = st.session_state.get('username', 'Accountant')
    shop_info = st.session_state.get('shop_info')
    shop_name = shop_info['name'] if shop_info else "Shop"
    current_time = datetime.now().strftime("%B %d, %Y")
    
    # Header
    st.markdown(f"""
    <div style="padding: 1.5rem 0 2rem 0;">
        <h1 style="color: var(--kma-primary); margin: 0 0 0.5rem 0; font-size: 2.25rem; font-weight: 700;">Accounting Dashboard 💰</h1>
        <p style="color: var(--text-secondary); margin: 0; font-size: 1.1rem;">Welcome {username} • {current_time} • {shop_name}</p>
    </div>
    """, unsafe_allow_html=True)
    
    # Financial metrics
    col1, col2, col3, col4 = st.columns(4)
    with col1:
        create_metric_card("Today's Revenue", "AED 1,240", "+15%", "normal")
    with col2:
        create_metric_card("Monthly Total", "AED 28,500", "+8.2%", "normal")
    with col3:
        create_metric_card("Pending Payments", "AED 3,200", "12 invoices", "inverse")
    with col4:
        create_metric_card("Profit Margin", "32%", "+2% this month", "normal")
    
    # Accounting quick actions
    st.markdown("### Financial Management")
    col1, col2, col3 = st.columns(3)
    
    with col1:
        if st.button("📊 Financial Reports", use_container_width=True):
            st.session_state.current_page = "reports"
            st.rerun()
    
    with col2:
        if st.button("💳 Accounting Module", use_container_width=True):
            st.session_state.current_page = "accounting"
            st.rerun()
    
    with col3:
        if st.button("📈 View Analytics", use_container_width=True):
            st.session_state.current_page = "reports"
            st.rerun()

def show_staff_dashboard():
    """Staff-specific dashboard with limited access"""
    username = st.session_state.get('username', 'Staff')
    shop_info = st.session_state.get('shop_info')
    shop_name = shop_info['name'] if shop_info else "Shop"
    current_time = datetime.now().strftime("%B %d, %Y")
    
    # Header
    st.markdown(f"""
    <div style="padding: 1.5rem 0 2rem 0;">
        <h1 style="color: var(--kma-primary); margin: 0 0 0.5rem 0; font-size: 2.25rem; font-weight: 700;">Staff Dashboard 👤</h1>
        <p style="color: var(--text-secondary); margin: 0; font-size: 1.1rem;">Welcome {username} • {current_time} • {shop_name}</p>
    </div>
    """, unsafe_allow_html=True)
    
    # Staff-relevant metrics
    col1, col2, col3, col4 = st.columns(4)
    with col1:
        create_metric_card("My Tasks", "8", "3 pending", "normal")
    with col2:
        create_metric_card("Orders Today", "12", "+3 vs yesterday", "normal")
    with col3:
        create_metric_card("Completed", "45", "This week", "normal")
    with col4:
        create_metric_card("Status", "Active", "Online", "normal")
    
    # Staff workflow actions
    st.markdown("### Daily Tasks")
    col1, col2, col3 = st.columns(3)
    
    with col1:
        if st.button("📝 New Booking", use_container_width=True):
            st.session_state.current_page = "booking"
            st.rerun()
    
    with col2:
        if st.button("✂️ Process Orders", use_container_width=True):
            st.session_state.current_page = "cutting"
            st.rerun()
    
    with col3:
        if st.button("🚚 Deliveries", use_container_width=True):
            st.session_state.current_page = "delivery"
            st.rerun()

def show_dashboard_content():
    """Display the main dashboard content area with updated sections."""
    # Main content
    st.title("📊 Dashboard")
    
    # Dashboard overview with new sections
    col1, col2, col3, col4, col5, col6, col7 = st.columns(7)
    
    try:
        conn = get_db_connection()
        if not conn:
            # Set default values if database connection fails
            booked_orders = in_cutting = in_stitching = stitching_queue_count = deliveries_pending = feedback_pending = qa_pending = 0
        else:
            cursor = conn.cursor()
            shop_id = st.session_state.get('current_shop_id', 1)
            
            # Booked Orders (only status='booked', not yet in cutting)
            cursor.execute("""
                SELECT COUNT(*) FROM bookings 
                WHERE shop_id = %s AND status = 'booked'
            """, (shop_id,))
            result = cursor.fetchone()
            booked_orders = result[0] if result else 0
            
            # In Cutting (status='cutting')
            cursor.execute("""
                SELECT COUNT(*) FROM bookings 
                WHERE shop_id = %s AND status = 'cutting'
            """, (shop_id,))
            result = cursor.fetchone()
            in_cutting = result[0] if result else 0
            
            # Stitching Queue = tailors with pending QA status (not sent to QA yet)
            cursor.execute("""
                SELECT COUNT(*) FROM stitching_process sp
                JOIN bookings b ON sp.booking_id = b.id
                WHERE b.shop_id = %s AND sp.shop_id = %s
                AND sp.qa_check_status = 'pending'
            """, (shop_id, shop_id))
            result = cursor.fetchone()
            stitching_queue_count = result[0] if result else 0
            
            # In Stitching = items actively being stitched (in stitching_process table)
            cursor.execute("""
                SELECT COUNT(DISTINCT sp.booking_id) FROM stitching_process sp
                JOIN bookings b ON sp.booking_id = b.id
                WHERE b.shop_id = %s AND sp.shop_id = %s
                AND sp.stitching_status IN ('pending', 'in_progress')
            """, (shop_id, shop_id))
            result = cursor.fetchone()
            in_stitching = result[0] if result else 0
            
            # Deliveries Pending
            cursor.execute("""
                SELECT COUNT(DISTINCT b.id) FROM bookings b
                JOIN stitching_process sp ON b.id = sp.booking_id
                LEFT JOIN delivery_process d ON b.id = d.booking_id
                WHERE b.shop_id = %s AND sp.shop_id = %s
                AND b.status = 'ready' 
                AND sp.qa_check_status = 'passed'
                AND d.booking_id IS NULL
            """, (shop_id, shop_id))
            result = cursor.fetchone()
            deliveries_pending = result[0] if result else 0
            
            # Customer Feedback Pending (customers after 1 week of delivery)
            cursor.execute("""
                SELECT COUNT(DISTINCT d.booking_id) FROM delivery_process d
                JOIN bookings b ON d.booking_id = b.id
                WHERE b.shop_id = %s AND d.shop_id = %s
                AND d.actual_delivery_date <= CURRENT_DATE - INTERVAL '7 days'
                AND (d.customer_feedback IS NULL OR d.customer_feedback = '')
            """, (shop_id, shop_id))
            result = cursor.fetchone()
            feedback_pending = result[0] if result else 0
            
            # QA/QC Pending (items completed in stitching but awaiting QA check)
            # Count distinct bills, not individual tailor records
            cursor.execute("""
                SELECT COUNT(DISTINCT sp.bill_number) FROM stitching_process sp
                JOIN bookings b ON sp.booking_id = b.id
                WHERE b.shop_id = %s AND sp.shop_id = %s
                AND sp.stitching_status = 'completed'
                AND sp.qa_check_status = 'pending'
            """, (shop_id, shop_id))
            result = cursor.fetchone()
            qa_pending = result[0] if result else 0
            
            cursor.close()
            conn.close()
        
        # Make entire metrics clickable with navigation to specific tabs        
        with col1:
            if st.button(f"**📝 Booked Orders**\n\n# **{booked_orders}**", key="dashboard_metric_booking", help="Click to start new cutting task", use_container_width=True):
                st.session_state['current_page'] = 'cutting'
                st.session_state['cutting_tab'] = 'New Cutting Task'
                st.rerun()
                
        with col2:
            if st.button(f"**✂️ In Cutting**\n\n# **{in_cutting}**", key="dashboard_metric_cutting", help="Click to view cutting queue", use_container_width=True):
                st.session_state['current_page'] = 'cutting'
                st.session_state['cutting_tab'] = 'Cutting Queue'
                st.rerun()
                
        with col3:
            if st.button(f"**🪡 In Stitching**\n\n# **{in_stitching}**", key="dashboard_metric_in_stitching", help="Click to start new stitching task", use_container_width=True):
                st.session_state['current_page'] = 'stitching'
                st.session_state['stitching_tab'] = 'New Stitching Task'
                st.rerun()
                
        with col4:
            if st.button(f"**📋 Stitching Queue**\n\n# **{stitching_queue_count}**", key="dashboard_metric_stitching_queue", help="Click to view stitching queue", use_container_width=True):
                st.session_state['current_page'] = 'stitching'
                st.session_state['stitching_tab'] = 'Stitching Queue'
                st.rerun()
                
        with col5:
            if st.button(f"**🔍 QA/QC Check**\n\n# **{qa_pending}**", key="dashboard_metric_qa", help="Click to perform quality checks", use_container_width=True):
                st.session_state['current_page'] = 'stitching'
                st.session_state['stitching_tab'] = 'QA/QC Check'
                st.rerun()
                
        with col6:
            if st.button(f"**📦 Deliveries Pending**\n\n# **{deliveries_pending}**", key="dashboard_metric_delivery", help="Click to view ready for delivery", use_container_width=True):
                st.session_state['current_page'] = 'delivery'
                st.session_state['delivery_tab'] = 'Ready for Delivery'
                st.rerun()
                
        with col7:
            if st.button(f"**💬 Customer Feedback**\n\n# **{feedback_pending}**", key="dashboard_metric_feedback", help="Click to view customer feedback", use_container_width=True):
                st.session_state['current_page'] = 'delivery'
                st.session_state['delivery_tab'] = 'Customer Feedback'
                st.rerun()
            
    except Exception as e:
        st.error(f"Error loading dashboard data: {str(e)}")
    
    
    st.divider()
    
    # Search Section
    search_section()
    
    st.divider()
    
    # Quick actions
    st.subheader("Quick Actions")
    col1, col2, col3 = st.columns(3)
    
    with col1:
        if st.button("📝 New Booking", use_container_width=True):
            st.session_state['current_page'] = 'booking'
            st.session_state['booking_tab'] = 'New Booking'
            st.rerun()
    
    with col2:
        if st.button("📊 View Reports", use_container_width=True):
            st.session_state['current_page'] = 'reports'
            st.rerun()
    
    with col3:
        if st.button("💰 Accounting", use_container_width=True):
            st.session_state['current_page'] = 'accounting'
            st.rerun()
    
    # Recent activity
    st.subheader("Recent Activity")
    try:
        conn = get_db_connection()
        if not conn:
            recent_bookings = []
        else:
            cursor = conn.cursor()
            
            # Get current shop_id from session
            current_shop_id = st.session_state.get('current_shop_id')
            
            if current_shop_id:
                cursor.execute("""
                    SELECT bill_number, customer_name, mobile1, status, created_at, total_amount, booking_date
                    FROM bookings 
                    WHERE shop_id = %s
                    ORDER BY created_at DESC 
                    LIMIT 10
                """, (current_shop_id,))
            else:
                # For super admin without shop context, show all
                cursor.execute("""
                    SELECT bill_number, customer_name, mobile1, status, created_at, total_amount, booking_date
                    FROM bookings 
                    ORDER BY created_at DESC 
                    LIMIT 10
                """)
            
            recent_bookings = cursor.fetchall()
            cursor.close()
            conn.close()
        
        if recent_bookings:
            for booking in recent_bookings:
                col1, col2, col3, col4, col5, col6 = st.columns([1.5, 2, 1.5, 1.5, 1.5, 1.5])
                with col1:
                    st.write(f"**{booking[0]}**")
                with col2:
                    st.write(booking[1])
                with col3:
                    st.write(booking[2] if booking[2] else 'N/A')
                with col4:
                    # Show booking date if it exists
                    if booking[6]:  # booking_date is at index 6
                        booking_date_str = booking[6].strftime('%d/%m/%Y') if hasattr(booking[6], 'strftime') else str(booking[6])
                        st.write(booking_date_str)
                    else:
                        st.write('N/A')
                with col5:
                    status_color = {
                        'booked': '🔵',
                        'cutting': '🟡',
                        'stitching': '🟠',
                        'ready': '🟢',
                        'delivered': '✅'
                    }.get(booking[3], '⚪')
                    st.write(f"{status_color} {booking[3].title()}")
                with col6:
                    st.write(f"AED {booking[5]:.2f}")
        else:
            st.info("No recent bookings found.")
            
    except Exception as e:
        st.error(f"Error loading recent activity: {str(e)}")

# Page Functions
def show_booking_page():
    # Import and run the existing booking module main function
    import importlib.util
    spec = importlib.util.spec_from_file_location("booking_module", "modules/1_booking.py")
    if spec and spec.loader:
        booking_module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(booking_module)
        booking_module.main()
    else:
        st.error("❌ Could not load booking module")

def show_cutting_page():
    # Import and run the existing cutting module main function
    import importlib.util
    spec = importlib.util.spec_from_file_location("cutting_module", "modules/2_cutting.py")
    if spec and spec.loader:
        cutting_module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cutting_module)
        cutting_module.main()

def show_stitching_page():
    # Import and run the existing stitching module main function
    import importlib.util
    spec = importlib.util.spec_from_file_location("stitching_module", "modules/3_stitching.py")
    if spec and spec.loader:
        stitching_module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(stitching_module)
        stitching_module.main()

def show_delivery_page():
    # Import and run the existing delivery module main function
    import importlib.util
    spec = importlib.util.spec_from_file_location("delivery_module", "modules/4_delivery.py")
    if spec and spec.loader:
        delivery_module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(delivery_module)
        delivery_module.main()

def show_reports_page():
    # Import and run the existing reports module main function
    import importlib.util
    spec = importlib.util.spec_from_file_location("reports_module", "modules/5_reports.py")
    if spec and spec.loader:
        reports_module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(reports_module)
        reports_module.main()

def show_accounting_page():
    # Import and run the existing accounting module main function
    import importlib.util
    spec = importlib.util.spec_from_file_location("accounting_module", "modules/6_accounting.py")
    if spec and spec.loader:
        accounting_module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(accounting_module)
        accounting_module.main()

def show_customer_management_page():
    """Show enhanced customer management page"""
    import importlib.util
    spec = importlib.util.spec_from_file_location("customers_module", "modules/7_customer_management.py")
    if spec and spec.loader:
        customers_module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(customers_module)
        customers_module.main()

def show_customers_page():
    # Import and run the existing customer management module main function
    import importlib.util
    spec = importlib.util.spec_from_file_location("customers_module", "modules/7_customer_management.py")
    if spec and spec.loader:
        customers_module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(customers_module)
        customers_module.main()

def show_day_book_page():
    import importlib.util
    spec = importlib.util.spec_from_file_location("day_book_module", "modules/9_day_book.py")
    if spec and spec.loader:
        day_book_module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(day_book_module)
        day_book_module.show_day_book_page()

def show_inhouse_sales_page():
    import importlib.util
    spec = importlib.util.spec_from_file_location("inhouse_sales_module", "pages/10_inhouse_sales.py")
    if spec and spec.loader:
        inhouse_sales_module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(inhouse_sales_module)
        inhouse_sales_module.show_inhouse_sales_page()

def show_admin_page():
    """Show admin page with inline admin functionality"""
    from auth import create_user, delete_user, get_all_users, update_user_role
    
    # Check admin access
    user_role = st.session_state.get('user_role', '').lower()
    if user_role not in ['admin', 'accountant', 'super_admin', 'sub_admin']:
        st.error("🚫 Admin or Accountant access required. You don't have permission to access this page.")
        st.stop()
    
    # Admin panel header
    st.title("⚙️ Admin Panel")
    st.markdown("KMA GROUP OF TAILORING SHOP - System Administration")
    
    # Create tabs
    tab1, tab2, tab3 = st.tabs(["👥 User Management", "📊 System Statistics", "⚙️ System Settings"])
    
    with tab1:
        if user_role != 'admin':
            st.warning("🚫 User Management is restricted to Admin users only.")
            st.info("As an Accountant, you have access to System Statistics and System Settings tabs.")
            st.stop()
            
        st.markdown("### User Management")
        
        # Create new user section
        with st.expander("➕ Create New User", expanded=False):
            with st.form("create_user_form"):
                new_username = st.text_input("Username")
                new_password = st.text_input("Password", type="password")
                new_role = st.selectbox("Role", ["admin", "accountant", "staff"])
                
                if st.form_submit_button("Create User", type="primary"):
                    if new_username and new_password:
                        try:
                            success, message = create_user(new_username, new_password, new_role)
                            if success:
                                st.success(message)
                                st.rerun()
                            else:
                                st.error(message)
                        except Exception as e:
                            st.error(f"Error creating user: {str(e)}")
                    else:
                        st.error("Please fill in all fields")
        
        # Display existing users
        st.markdown("#### Existing Users")
        users = get_all_users()
        
        if users:
            for user_data in users:
                if len(user_data) == 5:
                    user_id, username, user_role, created_at, shop_name = user_data
                else:
                    user_id, username, user_role, created_at = user_data
                    shop_name = "Unknown"
                
                col1, col2, col3, col4 = st.columns([2, 1, 2, 1])
                
                with col1:
                    st.write(f"**{username}**")
                    st.write(f"Created: {created_at.strftime('%Y-%m-%d')}")
                    if shop_name and shop_name != "Unknown":
                        st.write(f"Shop: {shop_name}")
                
                with col2:
                    st.write(f"Role: {user_role}")
                
                with col3:
                    # Handle super_admin role properly
                    available_roles = ["admin", "accountant", "staff"]
                    if user_role == "super_admin":
                        available_roles.append("super_admin")
                        current_index = available_roles.index("super_admin")
                    else:
                        current_index = available_roles.index(user_role) if user_role in available_roles else 0
                    
                    new_role = st.selectbox(
                        "Change Role",
                        available_roles,
                        index=current_index,
                        key=f"role_{user_id}"
                    )
                    
                    if new_role != user_role:
                        if st.button("Update Role", key=f"update_{user_id}"):
                            success, message = update_user_role(user_id, new_role)
                            if success:
                                st.success(message)
                                st.rerun()
                            else:
                                st.error(message)
                
                with col4:
                    if st.button("🗑️ Delete", key=f"delete_{user_id}", type="secondary"):
                        success, message = delete_user(user_id, username)
                        if success:
                            st.success(message)
                            st.rerun()
                        else:
                            st.error(message)
            
            st.divider()
        else:
            st.info("No users found")
    
    with tab2:
        st.markdown("### System Statistics")
        st.info("🚧 System statistics will be available in future updates")
    
    with tab3:
        st.markdown("### System Settings")
        st.info("🚧 System settings will be available in future updates")

def show_user_management_page():
    """Show Super Admin user management page content"""
    from modules import super_admin_user_management
    super_admin_user_management.main()

def show_shop_user_management_page():
    """Show shop-specific user management for Super Admin when inside a shop"""
    from modules import super_admin_user_management
    super_admin_user_management.show_shop_context_user_management()

def clear_search_callback():
    """Callback to clear search fields - runs before widget creation"""
    # Clear all search-related session state
    st.session_state['dashboard_search_results'] = None
    st.session_state['search_type'] = None
    st.session_state['search_phone'] = None
    st.session_state['customer_info'] = None
    # Delete widget keys to reset them
    keys_to_delete = ['search_bill_input', 'search_phone_input']
    for key in keys_to_delete:
        if key in st.session_state:
            del st.session_state[key]

def search_section():
    """Comprehensive search functionality for tracking orders"""
    st.subheader("🔍 Order Search & Tracking")
    
    # Search form
    col1, col2, col3, col4 = st.columns([2, 2, 1, 1])
    
    with col1:
        bill_number = st.text_input("📋 Bill Number", placeholder="Enter 5-digit bill number (e.g., 12345)", key="search_bill_input")
    
    with col2:
        phone_number = st.text_input("📱 Phone Number", placeholder="Enter customer phone number", key="search_phone_input")
    
    with col3:
        st.write("")  # Empty space for alignment
        search_button = st.button("🔍 Search", type="primary", use_container_width=True, key="search_btn")
    
    with col4:
        st.write("")  # Empty space for alignment
        st.button("🗑️ Clear", use_container_width=True, key="clear_search_btn", on_click=clear_search_callback)
    
    # Handle search button
    if search_button:
        if bill_number or phone_number:
            search_results = search_order_details(bill_number, phone_number)
            if search_results:
                st.session_state['dashboard_search_results'] = search_results
                # Store search type for display logic
                st.session_state['search_type'] = 'phone' if phone_number else 'bill'
                st.session_state['search_phone'] = phone_number if phone_number else None
                
                # Get customer info for phone searches
                if phone_number and search_results:
                    mobile = search_results[0]['mobile1'] or search_results[0]['mobile2']
                    customer_info = get_customer_info_by_phone(mobile)
                    st.session_state['customer_info'] = customer_info
            else:
                st.session_state['dashboard_search_results'] = None
                st.session_state['customer_info'] = None
                st.warning("❌ No results found. Please check the Bill Number or Phone Number and try again.")
        else:
            st.session_state['dashboard_search_results'] = None
            st.session_state['customer_info'] = None
            st.error("⚠️ Please enter either a Bill Number or Phone Number to search.")
    
    # Display stored search results
    if 'dashboard_search_results' in st.session_state and st.session_state['dashboard_search_results']:
        search_type = st.session_state.get('search_type', 'bill')
        search_phone = st.session_state.get('search_phone')
        customer_info = st.session_state.get('customer_info')
        display_search_results(st.session_state['dashboard_search_results'], search_type, search_phone, customer_info)

def search_order_details(bill_number=None, phone_number=None):
    """Search for order details across all tables"""
    try:
        # Build the WHERE clause based on search criteria
        where_conditions = []
        params = []
        
        if bill_number:
            where_conditions.append("b.bill_number = %s")
            params.append(bill_number.strip())
        
        if phone_number:
            # Clean phone number for search
            clean_phone = ''.join(filter(str.isdigit, phone_number))
            where_conditions.append("(b.mobile1 LIKE %s OR b.mobile2 LIKE %s)")
            params.extend([f"%{clean_phone}%", f"%{clean_phone}%"])
        
        if not where_conditions:
            return None
        
        where_clause = " AND ".join(where_conditions)
        
        # Comprehensive query to get all related information including customer data
        # Note: We don't join stitching_process to avoid duplicate rows when multiple tailors are assigned
        query = f"""
            SELECT DISTINCT
                -- Booking details
                b.id as booking_id, b.bill_number, b.customer_name, b.mobile1, b.mobile2,
                b.no_of_kandura, b.total_amount, b.advance_payment, b.discount_amount, 
                b.balance_amount, b.delivery_date, b.booking_date, b.book_number, b.status, b.created_at, b.created_by,
                
                -- Customer details
                c.id as customer_id, c.total_purchase_count, c.current_tier,
                
                -- Cutting process details
                cp.id as cutting_id, cp.cutting_status, cp.cutting_master, cp.fabric_selection,
                cp.started_at as cutting_started, cp.completed_at as cutting_completed,
                
                -- Delivery details
                dp.id as delivery_id, dp.delivery_status, dp.balance_payable, dp.actual_delivery_date,
                dp.customer_feedback, dp.delivered_by, dp.alterations, dp.comments
                
            FROM bookings b
            LEFT JOIN customers c ON (
                (b.mobile1 = c.primary_phone_normalized OR b.mobile2 = c.primary_phone_normalized 
                 OR b.mobile1 = c.secondary_phone_normalized OR b.mobile2 = c.secondary_phone_normalized)
                AND c.shop_id = b.shop_id
                AND c.is_active = TRUE
                AND LOWER(TRIM(b.customer_name)) = LOWER(TRIM(c.customer_name))
            )
            LEFT JOIN cutting_process cp ON b.id = cp.booking_id
            LEFT JOIN delivery_process dp ON b.id = dp.booking_id
            
            WHERE {where_clause}
            ORDER BY b.created_at DESC
        """
        
        results = execute_query(query, params)
        return results
        
    except Exception as e:
        st.error(f"Error searching orders: {str(e)}")
        return None

def get_customer_info_by_phone(phone):
    """Get customer information by phone number"""
    try:
        from database import get_customer_by_phone
        customer = get_customer_by_phone(phone)
        return customer
    except Exception as e:
        print(f"Error getting customer info: {str(e)}")
        return None

def display_search_results(results, search_type='bill', search_phone=None, customer_info=None):
    """Display comprehensive search results"""
    
    # For phone search, show phone number as header with customer stats
    if search_type == 'phone' and search_phone:
        # Header row with customer info and Book Now button
        header_col1, header_col2 = st.columns([3, 1])
        
        with header_col1:
            st.markdown(f"### 📱 **Phone Number: {search_phone}**")
            
            # Get purchase count and tier from first result or customer_info
            purchase_count = 0
            tier = "Bronze"
            customer_name = results[0]['customer_name'] if results else "Unknown"
            
            if results and results[0].get('total_purchase_count') is not None:
                purchase_count = results[0]['total_purchase_count'] or 0
                tier = results[0].get('current_tier') or 'Bronze'
            elif customer_info:
                purchase_count = customer_info.get('total_purchase_count') or 0
                tier = customer_info.get('current_tier') or 'Bronze'
            
            # Display customer stats
            info_col1, info_col2, info_col3 = st.columns(3)
            with info_col1:
                st.metric("Customer", customer_name)
            with info_col2:
                st.metric("Total Purchases", purchase_count)
            with info_col3:
                tier_emoji = {"Bronze": "🥉", "Silver": "🥈", "Gold": "🥇", "Platinum": "💎"}.get(tier, "🥉")
                st.metric("Tier", f"{tier_emoji} {tier}")
        
        with header_col2:
            st.write("")  # Spacer
            st.write("")  # Spacer
            # Book Now button - navigate to booking page with phone number
            if st.button("📝 Book Now", type="primary", use_container_width=True, key="book_now_from_search"):
                # Store phone number for pre-fill in booking
                st.session_state['prefill_phone'] = search_phone
                st.session_state.current_page = 'booking'
                st.rerun()
        
        st.info(f"Found {len(results)} order(s) for this phone number")
        st.markdown("---")
    
    for result in results:
        # Create a container for each result
        with st.container():
            # Header with Bill Number and Status
            col1, col2, col3 = st.columns([2, 2, 1])
            
            with col1:
                bill_display = result['bill_number']
                if result.get('book_number'):
                    bill_display = f"{result['bill_number']} (Book: {result['book_number']})"
                st.markdown(f"### 📋 **Bill Number: {bill_display}**")
                st.write(f"**Customer:** {result['customer_name']}")
                # Display phone number
                mobile = result['mobile1'] or result['mobile2'] or 'N/A'
                st.write(f"**Phone:** {mobile}")
                # Display booking date only if it exists and is not None
                booking_date = result.get('booking_date')
                if booking_date is not None:
                    try:
                        booking_date_str = booking_date.strftime('%d/%m/%Y') if hasattr(booking_date, 'strftime') else str(booking_date)
                        st.write(f"**Booking Date:** {booking_date_str}")
                    except:
                        pass  # Skip if there's any issue with date formatting
            
            with col2:
                # Determine current process/status
                current_status = get_current_process_status(result)
                status_color = get_status_color(result['status'])
                st.markdown(f"### {status_color} **{current_status}**")
            
            with col3:
                st.metric("Total Amount", f"AED {result['total_amount']:.2f}")
                balance_display = 0.00 if result['status'] == 'delivered' else result['balance_amount']
                st.metric("Balance Due", f"AED {balance_display:.2f}")
            
            # WhatsApp messaging section
            st.write("")
            status = result['status']
            mobile1 = result['mobile1']
            mobile2 = result['mobile2']
            
            # Determine which mobile number to use for WhatsApp
            whatsapp_number = mobile1 or mobile2
            
            # If customer has 2 mobile numbers, show selection
            if mobile1 and mobile2:
                st.markdown("**📱 Select WhatsApp Number:**")
                whatsapp_choice = st.radio(
                    "Which mobile number has WhatsApp?",
                    options=[
                        f"Primary: {mobile1}",
                        f"Secondary: {mobile2}"
                    ],
                    key=f"whatsapp_choice_{result['booking_id']}",
                    horizontal=True
                )
                # Extract the selected number
                if "Secondary" in whatsapp_choice:
                    whatsapp_number = mobile2
                else:
                    whatsapp_number = mobile1
                st.write("")
            
            if whatsapp_number:
                # Create button columns based on status
                button_cols = st.columns(5)
                
                # Always show booking invoice button (use booking_id for unique keys)
                with button_cols[0]:
                    if st.button("📱 Booking Invoice", key=f"booking_msg_{result['booking_id']}", help="Send booking confirmation message"):
                        send_dashboard_booking_message(result, whatsapp_number)
                
                # Show ready notification for ready/delivered orders
                if status in ['ready', 'delivered']:
                    with button_cols[1]:
                        if st.button("📦 Ready Notification", key=f"ready_msg_{result['booking_id']}", help="Send order ready message"):
                            send_dashboard_ready_message(result, whatsapp_number)
                
                # Show feedback request for delivered orders
                if status == 'delivered':
                    with button_cols[2]:
                        if st.button("💬 Request Feedback", key=f"feedback_msg_{result['booking_id']}", help="Send feedback request"):
                            send_dashboard_feedback_message(result, whatsapp_number)
            
            st.divider()

def send_dashboard_booking_message(result, whatsapp_number):
    """Send booking invoice message from dashboard"""
    try:
        shop_name = st.session_state.get('shop_info', {}).get('name', 'Tailoring Shop')
        
        # Convert to float for calculations
        total_amount = float(result['total_amount'])
        
        # Format invoice data
        invoice_data = {
            'booking_no': result['bill_number'],
            'customer_name': result['customer_name'],
            'mobile': whatsapp_number,
            'qty': result['no_of_kandura'],
            'amount_before_vat': total_amount / 1.05,
            'vat': total_amount - (total_amount / 1.05),
            'advance': float(result['advance_payment']),
            'balance': float(result['balance_amount']),
            'delivery_date': result['delivery_date'].strftime('%Y-%m-%d') if result['delivery_date'] else 'TBD'
        }
        
        message = format_whatsapp_invoice_message(invoice_data, shop_name)
        send_whatsapp_message(whatsapp_number, message)
        st.success(f"📤 Booking invoice sent successfully to {whatsapp_number}!")
    except Exception as e:
        st.error(f"Error sending booking message: {str(e)}")

def send_dashboard_ready_message(result, whatsapp_number):
    """Send order ready notification from dashboard"""
    try:
        shop_name = st.session_state.get('shop_info', {}).get('name', 'Tailoring Shop')
        
        booking_data = {
            'bill_number': result['bill_number'],
            'customer_name': result['customer_name']
        }
        
        message = format_whatsapp_ready_message(booking_data, shop_name)
        send_whatsapp_message(whatsapp_number, message)
        st.success(f"📤 Ready notification sent successfully to {whatsapp_number}!")
    except Exception as e:
        st.error(f"Error sending ready notification: {str(e)}")

def send_dashboard_feedback_message(result, whatsapp_number):
    """Send feedback request from dashboard"""
    try:
        shop_name = st.session_state.get('shop_info', {}).get('name', 'Tailoring Shop')
        bill_number = result['bill_number']
        customer_name = result['customer_name']
        
        # Get delivery date
        delivery_date = result.get('delivery_date')
        delivery_date_str = delivery_date.strftime('%d/%m/%Y') if delivery_date else ''
        
        # Create feedback link with pre-filled customer info
        from urllib.parse import quote
        base_url = "https://docs.google.com/forms/d/e/1FAIpQLSdlX1-ERumSNiyrI7h_moC0FvrNb95JtmnOi-P2GkpJRmvcCw/viewform"
        feedback_link = f"{base_url}?entry.2074529562={quote(customer_name)}&entry.1729964701={quote(whatsapp_number)}"
        
        message = f"""السلام عليكم ورحمة الله وبركاته 🤲🕊️

✨ *{shop_name}* ✨

شكرًا لاختياركم خدماتنا. 🙏  

💬 *طلب تقييم تجربتكم*

عزيزي *{customer_name}*،  

نأمل أن تكون راضيًا عن طلبكم الأخير! 🌟  

📋 رقم الإيصال: *{bill_number}*"""
        
        if delivery_date_str:
            message += f"""  
📅 تم التسليم بتاريخ: {delivery_date_str}"""
        
        message += f"""  

ملاحظاتكم تهمنا وتساعدنا على تحسين خدماتنا. 🙏  

نرجو منكم تخصيص دقيقتين فقط لمشاركة رأيكم معنا عبر الرابط التالي:  
📝 {feedback_link}

💙 شكرًا لاختياركم *{shop_name}*! 
رضاكم هو أولويتنا دائمًا! ⭐"""
        
        send_whatsapp_message(whatsapp_number, message)
        st.success(f"📤 Feedback request sent successfully to {whatsapp_number}!")
    except Exception as e:
        st.error(f"Error sending feedback request: {str(e)}")

def get_current_process_status(result):
    """Determine the current process status with detailed information"""
    status = result['status']
    
    if status == 'booked':
        return "📝 Order Booked - Waiting for Cutting Process"
    elif status == 'cutting':
        if result.get('cutting_status') == 'in_progress':
            return "✂️ Currently in Cutting Process"
        elif result.get('cutting_status') == 'completed':
            return "✂️ Cutting Completed - Ready for Stitching"
    elif status == 'stitching':
        if result.get('stitching_status') == 'in_progress':
            return "🪡 Currently in Stitching Process"
        elif result.get('stitching_status') == 'completed':
            if result.get('qa_check_status') == 'pending':
                return "🔍 Stitching Completed - Pending QA Check"
            elif result.get('qa_check_status') == 'passed':
                return "✅ QA Passed - Ready for Delivery"
            elif result.get('qa_check_status') == 'failed':
                return "❌ QA Failed - Back to Stitching"
        else:
            # Default for stitching status when details not available
            return "🪡 In Stitching Process"
    elif status == 'ready':
        return "🎯 Order Ready for Pickup/Delivery"
    elif status == 'delivered':
        return "✅ Order Delivered Successfully"
    
    return f"📊 Status: {status.title()}"

def get_status_color(status):
    """Get color emoji for status"""
    status_colors = {
        'booked': '🔵',
        'cutting': '🟡', 
        'stitching': '🟠',
        'ready': '🟢',
        'delivered': '✅'
    }
    return status_colors.get(status, '⚪')

if __name__ == "__main__":
    main()
