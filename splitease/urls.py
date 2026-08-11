"""splitease URL Configuration"""
from django.contrib import admin
from django.urls import path, include
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_not_required 

urlpatterns = [
    path('admin/', admin.site.urls),
    path('webpush/', include('webpush.urls')),

    # Auth - login/logout only. There is NO registration URL on purpose:
    # only staff/admins can create user accounts (via /admin/ or the
    # `createfriend` management command).
    path('accounts/login/', auth_views.LoginView.as_view(
        template_name='registration/login.html',
        redirect_authenticated_user=True,
    ), name='login'),
    path('accounts/logout/', auth_views.LogoutView.as_view(), name='logout'),

    # Password reset
    # Password reset
    path('accounts/password-reset/', login_not_required(auth_views.PasswordResetView.as_view(
        template_name='registration/password_reset_form.html',
        email_template_name='registration/password_reset_email.html',
        success_url='/accounts/password-reset/done/',
    )), name='password_reset'),

    path('accounts/password-reset/done/', login_not_required(auth_views.PasswordResetDoneView.as_view(
        template_name='registration/password_reset_done.html',
    )), name='password_reset_done'), # <-- Added login_not_required

    path('accounts/reset/<uidb64>/<token>/', login_not_required(auth_views.PasswordResetConfirmView.as_view(
        template_name='registration/password_reset_confirm.html',
        success_url='/accounts/reset/done/',
    )), name='password_reset_confirm'),

    path('accounts/reset/done/', login_not_required(auth_views.PasswordResetCompleteView.as_view(
        template_name='registration/password_reset_complete.html',
    )), name='password_reset_complete'), # <-- Added login_not_required

    # Password change (for logged-in users)
    path('accounts/password_change/', auth_views.PasswordChangeView.as_view(
        template_name='registration/password_change_form.html',
        success_url='/accounts/password_change/done/',
    ), name='password_change'),
    path('accounts/password_change/done/', auth_views.PasswordChangeDoneView.as_view(
        template_name='registration/password_change_done.html',
    ), name='password_change_done'),

    path('', include('expenses.urls')),
]
