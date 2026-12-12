from django.contrib import admin

# Register your models here.

from .models import Region, Country, Profile, Name, Description

admin.site.register(Region)
admin.site.register(Country)
admin.site.register(Profile)
admin.site.register(Name)
admin.site.register(Description)
