from django.urls import path
from django.contrib.auth import views as auth_views
from . import views
from django.conf import settings
from django.conf.urls.static import static

urlpatterns = [
    # --- ICON 1: HOUSE (Dashboard Home) ---
    path('', views.dashboard, name='dashboard'),
    
    # --- ICON 2: CIRCLE-USER (Manager Oversight / Expenditure) ---
    path('manager-oversight/', views.manager_panel, name='manager_dashboard'),
    
    # --- ICON 3: LIST-CHECK (Bill Audit Vault) ---
    path('bill-audit-history/', views.bill_history, name='bill_history'), 
    
    # --- ICON 4: CHART-LINE (Trends) ---
    path('trends/', views.monthly_trends, name='trends'),

    # Developer Specific Actions
    path('log-activity/', views.log_activity, name='log_activity'),
    path('history/', views.history, name='history'),
    
    # Auth Routes
    path('login/', views.login_view, name='login'),
    path('register/', views.register_view, name='register'),
    path('logout/', auth_views.LogoutView.as_view(next_page='login'), name='logout'),
    
    # Data & PDF Export
    path('export-pdf/', views.export_pdf, name='export_pdf'),
    path('export-manager-pdf/', views.export_manager_pdf, name='export_manager_pdf'),
    path('delete-entry/<int:entry_id>/', views.delete_entry, name='delete_entry'),
 

] + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)