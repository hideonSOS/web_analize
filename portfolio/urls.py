from django.urls import path

from . import views

app_name = 'portfolio'

urlpatterns = [
    path('', views.index, name='index'),
    path('stocks/', views.stocks, name='stocks'),
    path('stocks/<str:scope>/', views.stock_focus, name='stock_focus'),
    path('register/', views.register, name='register'),
    path('drill/', views.drill, name='drill'),
    path('dividends/', views.dividends, name='dividends'),
    path('export/holdings.csv', views.export_holdings_csv, name='export_holdings'),
    path('export/diary.csv', views.export_diary_csv, name='export_diary'),
    path('import/fix/', views.import_fix_csv, name='import_fix'),
    path('review/', views.review, name='review'),
]
