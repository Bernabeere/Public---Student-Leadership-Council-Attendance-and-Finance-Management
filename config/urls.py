
from django.contrib import admin
from django.urls import path, include

urlpatterns = [
    path('admin/', admin.site.urls),

    path('', include('slc_authentication.urls')),

    path(
        'members/',
        include('slc_members.urls')
    ),
]
