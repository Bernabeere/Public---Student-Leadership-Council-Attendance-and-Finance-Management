from django.urls import path
from . import views

urlpatterns = [
    path('', views.login_view, name='login'),

    path('dashboard/', views.dashboard_view, name='dashboard'),

    path('logout/', views.logout_view, name='logout'),

    # CHANGE OWN PASSWORD
    path(
        'account/password/',
        views.change_password,
        name='change_password'
    ),

    # ACCOUNT MANAGEMENT
    path(
        'accounts/',
        views.account_list,
        name='account_list'
    ),

    path(
        'accounts/add/',
        views.add_account,
        name='add_account'
    ),

    path(
        'accounts/edit/<int:user_id>/',
        views.edit_account,
        name='edit_account'
    ),

    path(
        'accounts/<int:user_id>/reset-password/',
        views.reset_account_password,
        name='reset_account_password'
    ),
]