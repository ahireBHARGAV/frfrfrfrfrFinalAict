
import os
from datetime import datetime

from django.http import HttpResponse
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib.auth import login, authenticate, logout
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.models import User
from django.contrib import messages
from django.db.models import Sum
from django.db.models.functions import TruncMonth

from reportlab.lib.pagesizes import A4
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib import colors

from .models import BillUpload, CarbonEntry, Category, Profile
from .forms import ExtendedRegisterForm
from .utils import render_to_pdf

import google.generativeai as genai
from PIL import Image

# Load API key from environment variable
GEMINI_API_KEY = os.environ.get('GEMINI_API_KEY', '')
if GEMINI_API_KEY:
    genai.configure(api_key=GEMINI_API_KEY)

# ─── AUTH VIEWS ────────────────────────────────────────────────────────────────

def login_view(request):
    if request.method == "POST":
        form = AuthenticationForm(data=request.POST)
        if form.is_valid():
            user = form.get_user()
            login(request, user)

            next_url = request.GET.get('next')
            if not next_url or next_url == '/' or 'login' in next_url:
                if user.is_staff:
                    return redirect('manager_dashboard')
                else:
                    return redirect('dashboard')
            return redirect(next_url)
    else:
        form = AuthenticationForm()

    return render(request, 'core/login.html', {'form': form})


def register_view(request):
    if request.method == "POST":
        form = ExtendedRegisterForm(request.POST)
        if form.is_valid():
            user = form.save()
            user.profile.department = form.cleaned_data.get('department')
            user.profile.save()
            login(request, user)
            return redirect('dashboard')
    else:
        form = ExtendedRegisterForm()
    return render(request, 'core/register.html', {'form': form})


# ─── DASHBOARD VIEWS ──────────────────────────────────────────────────────────

@login_required
def dashboard(request):
    latest_result = None
    new_bill_tip = ""

    # POST Logic (Manager bill upload)
    if request.method == "POST" and 'bill_img' in request.FILES:
        file = request.FILES.get('bill_img')
        b_type = request.POST.get('b_type')
        manual_val = request.POST.get('manual_val')

        if not b_type:
            messages.error(request, "Please select a bill type.")
            return redirect('dashboard')

        if file:
            try:
                bill = BillUpload.objects.create(manager=request.user, bill_image=file, bill_type=b_type)

                if manual_val and manual_val.strip():
                    bill.extracted_value = float(manual_val)
                    new_bill_tip = f"Manual Audit: Strategic reduction for {bill.get_bill_type_display()}."
                    latest_result = bill
                else:
                    model = genai.GenerativeModel('models/gemini-2.5-flash')
                    img = Image.open(bill.bill_image.path)
                    response = model.generate_content(["Find units. Return ONLY numerical value.", img])
                    bill.extracted_value = float(response.text.strip())
                    new_bill_tip = model.generate_content(f"Suggest 1 tip for {bill.extracted_value} units.").text
                    latest_result = bill

                bill.save()
                messages.success(request, "Data Analysed Successfully!")
            except Exception as e:
                print(f"DEBUG CRASH: {str(e)}")
                messages.error(request, "AI Analysis quota exceeded. Please use manual entry.")
                new_bill_tip = "AI node busy. Suggestion: Optimize server cooling loads."
                latest_result = BillUpload.objects.filter(manager=request.user).order_by('-uploaded_at').first()

    # Role-Based Context
    if request.user.is_staff:
        dev_total = CarbonEntry.objects.aggregate(Sum('co2_total'))['co2_total__sum'] or 0
        bill_total_units = BillUpload.objects.aggregate(Sum('extracted_value'))['extracted_value__sum'] or 0
        grand_total = dev_total + (bill_total_units * 0.85)

        context = {
            'company_total': grand_total,
            'is_manager': True,
            'latest_result': latest_result,
            'ai_tip': new_bill_tip if new_bill_tip else "Ready for new audit scan.",
            'stats': {
                'active_nodes': User.objects.count(),
                'bill_units': round(bill_total_units, 1),
                'offset_target': round(grand_total / 21, 1),
            }
        }
    else:
        user_entries = CarbonEntry.objects.filter(user=request.user).order_by('-created_at')
        user_total = user_entries.aggregate(Sum('co2_total'))['co2_total__sum'] or 0

        # Mature fallback
        dev_ai_tip = "Consider auditing background processes to minimize unnecessary energy draw."

        if user_total > 0:
            try:
                model = genai.GenerativeModel('models/gemini-2.5-flash') 
                
                # Professional, consultant-style prompt
                prompt = (
                    f"My carbon impact is {round(user_total, 2)} kg CO2. "
                    "As a professional sustainability advisor, provide ONE sophisticated, "
                    "actionable, and single-sentence strategy to reduce this footprint. "
                    "Use clear, mature language. Avoid childish tips like 'turn off lights' "
                    "and avoid complex coding jargon. Do not use quotes."
                )
                
                response = model.generate_content(prompt)
                dev_ai_tip = response.text.strip()
            except Exception as e:
                print(f"DEBUG DEV AI CRASH: {str(e)}")

        context = {
            'is_manager': False,
            'metrics': {
                'total': round(user_total, 2),
                'ai_tip': dev_ai_tip
            },
            'user_entries': user_entries
        }

    return render(request, 'core/dashboard.html', context)


# ─── MANAGER VIEWS ─────────────────────────────────────────────────────────────

@staff_member_required
def manager_panel(request):
    latest_result = None
    ai_tip = ""

    if request.method == "POST":
        file = request.FILES.get('bill_img')
        bill_type = request.POST.get('b_type')

        if file:
            bill = BillUpload.objects.create(manager=request.user, bill_image=file, bill_type=bill_type)
            try:
                model = genai.GenerativeModel('models/gemini-2.5-flash')
                img = Image.open(bill.bill_image.path)

                response = model.generate_content(["Find total consumption value. Return ONLY numerical value.", img])
                bill.extracted_value = float(response.text.strip())
                bill.save()

                tip_prompt = f"This utility bill shows {bill.extracted_value} units of {bill.bill_type}. Give one short, actionable executive tip to reduce this specific footprint."
                ai_tip = model.generate_content(tip_prompt).text

                latest_result = bill
                messages.success(request, "AI Analysis Complete!")
            except Exception as e:
                print(f"DEBUG CRASH: {str(e)}")
                messages.error(request, "AI Analysis quota exceeded. Please use manual entry.")

    dev_reports = User.objects.annotate(total_carbon=Sum('carbonentry__co2_total')).order_by('-total_carbon')

    context = {
        'reports': dev_reports,
        'latest_result': latest_result,
        'ai_tip': ai_tip,
    }
    return render(request, 'core/manager_dashboard.html', context)


@staff_member_required
def bill_history(request):
    """Bill Audit Archive"""
    bills = BillUpload.objects.all().order_by('-uploaded_at')
    return render(request, 'core/bill_history.html', {'bills': bills})


@staff_member_required
def export_manager_pdf(request):
    response = HttpResponse(content_type='application/pdf')
    response['Content-Disposition'] = 'attachment; filename="GreenStep_Global_Audit.pdf"'

    doc = SimpleDocTemplate(response, pagesize=A4)
    elements = []
    styles = getSampleStyleSheet()

    elements.append(Paragraph("GreenStep: Organizational ESG Audit Report", styles['Title']))
    elements.append(Paragraph(f"Generated on: {datetime.now().strftime('%Y-%m-%d %H:%M')}", styles['Normal']))
    elements.append(Spacer(1, 20))

    # Developer Expenditure
    elements.append(Paragraph("1. Developer Operational Impact", styles['Heading2']))
    dev_data = [["Developer", "Department", "Total CO2 (kg)"]]

    users = User.objects.select_related('profile').annotate(
        total=Sum('carbonentry__co2_total')).order_by('-total')

    for user in users:
        dev_data.append([
            user.username,
            user.profile.get_department_display(),
            f"{user.total or 0:.2f}"
        ])

    t1 = Table(dev_data, colWidths=[150, 150, 100])
    t1.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#1e293b')),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
        ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
    ]))
    elements.append(t1)
    elements.append(Spacer(1, 20))

    # AI-Analyzed Infrastructure
    elements.append(Paragraph("2. Master Utility & Infrastructure (AI Verified)", styles['Heading2']))
    bill_data = [["Date", "Type", "Units (kWh)", "CO2 Impact"]]

    bills = BillUpload.objects.all().order_by('-uploaded_at')
    for b in bills:
        bill_data.append([
            b.uploaded_at.strftime('%Y-%m-%d'),
            b.bill_type,
            f"{b.extracted_value:.1f}",
            f"{b.extracted_value * 0.85:.2f} kg"
        ])

    t2 = Table(bill_data, colWidths=[100, 100, 100, 100])
    t2.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#166534')),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
        ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
    ]))
    elements.append(t2)

    # Final Summary
    elements.append(Spacer(1, 30))
    total_dev = users.aggregate(Sum('carbonentry__co2_total'))['carbonentry__co2_total__sum'] or 0
    total_bills = (bills.aggregate(Sum('extracted_value'))['extracted_value__sum'] or 0) * 0.85
    grand_total = total_dev + total_bills

    elements.append(Paragraph(f"TOTAL ORGANIZATIONAL FOOTPRINT: {grand_total:.2f} kg CO2", styles['Heading1']))

    doc.build(elements)
    return response


# ─── EMPLOYEE VIEWS ────────────────────────────────────────────────────────────

@login_required
def log_activity(request):
    if request.method == "POST":
        commute_mode = request.POST.get('commute_mode', 'CAR')
        commute_dist = request.POST.get('commute_dist', '0')
        hours_worked = request.POST.get('hours_worked', '0')
        vcpu_hours = request.POST.get('vcpu_hours', '0')

        log_data = [
            (commute_dist, commute_mode),
            (hours_worked, 'Office Energy'),
            (vcpu_hours, 'Cloud Infrastructure')
        ]

        for value, cat_name in log_data:
            try:
                float_val = float(value) if value else 0
                if float_val > 0:
                    category = Category.objects.get(name__iexact=cat_name)
                    CarbonEntry.objects.create(
                        user=request.user,
                        category=category,
                        value=float_val
                    )
            # THE FIX: Stop silently failing. Send an error message to the frontend!
            except Category.DoesNotExist:
                messages.error(request, f"CRITICAL: Cannot find category '{cat_name}' in the database! Please check Admin Panel spelling.")
            except Exception as e:
                messages.error(request, f"System error while saving {cat_name}: {str(e)}")

        return redirect('dashboard')

    return render(request, 'core/log_activity.html')


@login_required
def history(request):
    entries = CarbonEntry.objects.filter(user=request.user).order_by('-created_at')
    return render(request, 'core/history.html', {'entries': entries})


@login_required
def delete_entry(request, entry_id):
    entry = get_object_or_404(CarbonEntry, id=entry_id, user=request.user)
    if request.method == "POST":
        entry.delete()
    return redirect('dashboard')


@login_required
def export_pdf(request):
    user_entries = CarbonEntry.objects.filter(user=request.user).order_by('-created_at')
    total = user_entries.aggregate(Sum('co2_total'))['co2_total__sum'] or 0

    context = {
        'user': request.user,
        'entries': user_entries,
        'total': total,
        'dept': request.user.profile.get_department_display(),
        'date': datetime.now(),
    }

    pdf = render_to_pdf('core/audit_report.html', context)
    if pdf:
        response = HttpResponse(pdf, content_type='application/pdf')
        filename = f"Audit_Report_{request.user.username}.pdf"
        response['Content-Disposition'] = f"attachment; filename='{filename}'"
        return response
    return HttpResponse("Error generating PDF", status=400)


# ─── ANALYTICS VIEWS ──────────────────────────────────────────────────────────

@login_required
def monthly_trends(request):
    if request.user.is_staff:
        entries = CarbonEntry.objects.all()
        bill_monthly = (
            BillUpload.objects.annotate(month=TruncMonth('uploaded_at'))
            .values('month')
            .annotate(total=Sum('extracted_value'))
            .order_by('month')
        )
    else:
        entries = CarbonEntry.objects.filter(user=request.user)
        bill_monthly = []

    monthly_data = (
        entries.annotate(month=TruncMonth('created_at'))
        .values('month')
        .annotate(total_co2=Sum('co2_total'))
        .order_by('month')
    )

    labels = [data['month'].strftime("%b %Y") for data in monthly_data]
    values = [float(data['total_co2']) for data in monthly_data]

    context = {
        'labels': labels,
        'values': values,
        'monthly_data': monthly_data,
        'bill_monthly': bill_monthly,
        'current_month_val': values[-1] if values else 0,
    }

    return render(request, 'core/trends.html', context)