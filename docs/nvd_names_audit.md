# NVD names audit (2 January 2027)

The US vulnerability list (NVD) has no single name per product. Sophos Firewall has four, and CRQ asked for one: it called firewalls with known
holes "Checked – no known problems" (user test 2, item 1). So every catalogue product was compared with the whole NVD.

**How.** All 457,393 NVD entries (the yearly files, downloaded on 2 January 2027) were put in one local table of every vendor:product name marked
vulnerable. For each product all names with the same product word and the maker's other names were listed, and for each name: how many entries,
the newest year, which entries the names CRQ already had do not contain, and how the versions are written. A name was added only when it is the
same product with the same version numbers. Every product was then checked on an old and on a new version, before and after.

**Rules that came out of it**

- Some names stand for some versions only: "Mac OS X" is macOS 10, `database_11g` is version 11. They are asked only for those versions
  (`ONLY_FOR` in app/intel/editions.py).
- `a:microsoft:edge` was another program until January 2020; those entries are left out for Edge 79 and newer, and kept for older versions.
- Old names hold entries for "every version". Whether a version is years newer is now judged with the main name's list too (app/intel/unbounded.py).
- A limit that is a date ("osTicket up to 2022-05-19") is "can't be compared", no longer a huge version number. Android is the exception: its dates are real.

**What this audit can't fix.** NVD leaves many newer entries without any product name (it can't keep up). A search of the texts since 2023 found such
entries for Veeam Backup (29), PAN-OS (36), NetScaler (37), DSM (48), cPanel (70), RouterOS (21), FortiOS (18), SonicOS (17), OPNsense (26) and
Exchange (13), among others. CRQ can't see these through a product name. "No known problems" can therefore still be too good. The makers' own
"affected" lists in the CVE records (cve.org) would be the next source to add.

The number after a name is its entries in NVD and the newest year. "–" = no other name exists in NVD.

| Product | Name CRQ had | Added | Looked at and left out, and why |
|---|---|---|---|
| Tally Solutions TallyPrime | none | – | – |
| Tally Solutions Tally.ERP 9 | none | – | – |
| Busy Infotech BUSY Accounting Software | none | – | – |
| Marg ERP 9+ | none | – | – |
| Odoo | `a:odoo:odoo` (53, 2024) | – | – |
| Frappe ERPNext | `a:frappe:erpnext` (59, 2026) | – | `a:frappe:frappe` (49, 2026): the framework under ERPNext, numbered separately. Its 43 own problems are therefore NOT found through ERPNext |
| Vyapar | none | – | – |
| Zoho ManageEngine Desktop Central | `a:zohocorp:manageengine_desktop_central` (48, 2023) | `a:zohocorp:manageengine_endpoint_central` (8, 2025) | `a:zohocorp:manageengine_desktop_central_managed_service_providers` (2, 2021): the MSP edition; its 2 entries are in the main list too |
| Zoho ManageEngine ADSelfService Plus | `a:zohocorp:manageengine_adselfservice_plus` (51, 2025) | – | – |
| Microsoft Windows | none | – | – |
| Microsoft Windows Server | none | – | – |
| Canonical Ubuntu | `o:canonical:ubuntu_linux` (4121, 2026) | – | – |
| Debian | `o:debian:debian_linux` (10025, 2026) | – | – |
| Red Hat Enterprise Linux | `o:redhat:enterprise_linux` (1982, 2026) | – | – |
| Apple macOS | `o:apple:macos` (3822, 2026) | `o:apple:mac_os_x` (3207, 2023), `a:apple:mac_os_x` (14, 2020), `o:apple:mac_os` (3, 2016) | – |
| Google Android | `o:google:android` (8588, 2026) | – | – |
| Apple iOS | `o:apple:iphone_os` (4682, 2026) | – | – |
| Microsoft Office | `a:microsoft:office` (1025, 2026) | `a:microsoft:office_long_term_servicing_channel` (366, 2026) | `a:microsoft:office_2016` (109, 2026): names no version; the year is already asked under `a:microsoft:office`; `a:microsoft:office_2019` (294, 2026): the same; `a:microsoft:office_2021` (872, 2026): about 870 entries, all without a version, so nothing can be compared; `a:microsoft:office_2024` (872, 2026): the same |
| Microsoft 365 Apps for enterprise | `a:microsoft:365_apps` (1331, 2026) | – | – |
| Microsoft Excel | `a:microsoft:excel` (502, 2026) | `a:microsoft:office_excel` (9, 2009) | `a:microsoft:excel_for_mac` (25, 2017): Excel for Mac: "2016" there is not the Windows 2016 |
| Microsoft Outlook | `a:microsoft:outlook` (125, 2026) | `a:microsoft:office_outlook` (8, 2008) | `a:microsoft:outlook_2016` (1, 2022): one entry, with the version numbers of Outlook for Mac |
| Microsoft Teams | `a:microsoft:teams` (35, 2026) | – | – |
| Microsoft Exchange Server | `a:microsoft:exchange_server` (263, 2026) | `a:microsoft:exchange_server_subscription_edition` (57, 2026) | – |
| Microsoft SharePoint Server | `a:microsoft:sharepoint_server` (707, 2026), `a:microsoft:sharepoint_enterprise_server` (256, 2025) | `a:microsoft:office_sharepoint_server` (17, 2015) | `a:microsoft:sharepoint_foundation` (226, 2023): the free edition, a separate product; `a:microsoft:sharepoint_enterprise_server_2016` (3, 2018): entries from 2018 without any version |
| The Document Foundation LibreOffice | `a:libreoffice:libreoffice` (71, 2026) | – | – |
| Adobe Acrobat Reader | `a:adobe:acrobat_reader` (1085, 2026), `a:adobe:acrobat_reader_dc` (1832, 2026) | – | `a:adobe:acrobat` (1414, 2026): Acrobat, the paid program; `a:adobe:acrobat_dc` (1832, 2026): the same; `a:adobe:acrobat_reader_2017` (4, 2021): its 4 entries are in the main list too |
| Adobe Photoshop | `a:adobe:photoshop` (118, 2026) | `a:adobe:photoshop_cc` (77, 2020), `a:adobe:photoshop_2020` (24, 2021), `a:adobe:photoshop_2021` (1, 2021), `a:adobe:photoshop_2022` (1, 2023), `a:adobe:photoshop_2023` (1, 2023), `a:adobe:photoshop_2024` (1, 2023), `a:adobe:photoshop_cs6` (2, 2012), `a:adobe:photoshop_cs5.5` (3, 2012), `a:adobe:photoshop_cs5` (1, 2012), `a:adobe:photoshop_cs4` (4, 2012) | – |
| Autodesk AutoCAD | `a:autodesk:autocad` (168, 2026) | – | `a:autodesk:autocad_lt` (84, 2026): another product; its entries are in the AutoCAD list too; `a:autodesk:autocad_mechanical` (159, 2026): the same |
| Zoom Workplace | `a:zoom:workplace_desktop` (75, 2026), `a:zoom:workplace` (42, 2026), `a:zoom:meetings` (37, 2023), `a:zoom:zoom` (63, 2025) | `a:zoom:zoom_client_for_meetings` (2, 2021) | `a:zoom:workplace_virtual_desktop_infrastructure` (60, 2026): the plug-in for virtual desktops |
| Mozilla Thunderbird | `a:mozilla:thunderbird` (2087, 2026) | `a:mozilla:thunderbird_esr` (228, 2018) | – |
| 7-Zip | `a:7-zip:7-zip` (33, 2026) | `a:igor_pavlov:7-zip` (1, 2005) | `a:7-zip:p7zip` (5, 2022): the Unix port, numbered on its own |
| RARLAB WinRAR | `a:rarlab:winrar` (28, 2025) | – | `a:rarlab:unrar` (14, 2022): the separate command-line tool for Linux; `a:rarlab:rar` (2, 2025): RAR for Android |
| VideoLAN VLC media player | `a:videolan:vlc_media_player` (113, 2023) | `a:videolan:vlc` (10, 2014) | – |
| Notepad++ | `a:notepad-plus-plus:notepad\+\+` (20, 2026) | `a:notepad\+\+:notepad\+\+` (2, 2008), `a:don_ho:notepad\+\+` (1, 2014) | – |
| FileZilla Client | `a:filezilla-project:filezilla_client` (7, 2024) | `a:filezilla:filezilla` (6, 2007) | – |
| Google Chrome | `a:google:chrome` (8491, 2026) | `o:google:chrome` (2, 2017) | – |
| Mozilla Firefox | `a:mozilla:firefox` (3464, 2026) | `a:mozilla:firefox_esr` (487, 2024) | – |
| Microsoft Edge | `a:microsoft:edge_chromium` (328, 2026) | `a:microsoft:edge` (762, 2026) | `a:microsoft:edge_update` (3, 2025): the updater |
| Opera | `a:opera:opera_browser` (282, 2018), `a:opera:opera` (19, 2020) | `a:opera_software:opera_web_browser` (13, 2005), `a:opera_software:opera` (2, 2002) | – |
| Brave Browser | none | – | `a:brave:brave` (15, 2023): NVD files the Chromium problems under Chrome only, so a clean list here would prove nothing. Stays "can't check" |
| AnyDesk | `a:anydesk:anydesk` (19, 2026) | – | – |
| TeamViewer | `a:teamviewer:teamviewer` (15, 2024), `a:teamviewer:remote` (2, 2024) | – | – |
| Microsoft Remote Desktop Services | none | – | – |
| UltraVNC | `a:ultravnc:ultravnc` (5, 2010) | `a:uvnc:ultravnc` (37, 2026) | – |
| RealVNC Server | none | – | `a:realvnc:vnc_server` (2, 2022): 2 entries, the newest from 2022, while CVE-2026-137738 (before 7.19.1) is in NVD without any product name: CRQ would say "nothing found" for a server with a known hole. Stays "can't check" |
| OpenVPN | `a:openvpn:openvpn` (49, 2026) | `a:openvpn:openvpn_gui` (1, 2023) | `a:openvpn:connect` (8, 2026): OpenVPN Connect, another program; `a:openvpn:openvpn_access_server` (21, 2025): the paid server, another program |
| Fortinet FortiClient | `a:fortinet:forticlient` (85, 2026) | – | `a:fortinet:forticlient_endpoint_management_server` (6, 2024): FortiClient EMS: the server, another product; `a:fortinet:forticlient_sslvpn_client` (2, 2017): its entries are in the main list too; `h:fortinet:forticlient` (1, 2009): one entry from 2009 for FortiClient 3.0 |
| Cisco AnyConnect Secure Mobility Client | `a:cisco:anyconnect_secure_mobility_client` (69, 2024), `a:cisco:secure_client` (9, 2025) | – | – |
| OpenBSD OpenSSH | `a:openbsd:openssh` (147, 2026) | – | – |
| Simon Tatham PuTTY | `a:putty:putty` (36, 2026) | `a:simon_tatham:putty` (7, 2016) | – |
| Quick Heal Total Security | none | – | `a:quickheal:total_security` (14, 2025): 14 entries in ten years, and a 2024 problem is in NVD without a product name; a clean result would prove nothing |
| Quick Heal Seqrite Endpoint Security | none | – | `a:seqrite:end_point_security` (2, 2023): 2 entries; a clean result would prove nothing |
| K7 Computing K7 Total Security | none | – | `a:k7computing:total_security` (25, 2018): nothing new since 2018; a clean result would prove nothing |
| Microsoft Defender Antivirus | none | – | `a:microsoft:malware_protection_engine` (32, 2026): the engine, which updates itself and has other numbers than the program |
| ESET NOD32 Antivirus | none | – | `a:eset:nod32_antivirus` (26, 2024): the same product, 26 entries up to 2024. Left at "can't check" because antivirus programs update themselves daily and NVD follows them unevenly; could be added if wanted |
| Kaspersky Anti-Virus | none | – | `a:kaspersky:anti-virus` (8, 2022): gives dates, not versions; `a:kaspersky:kaspersky_anti-virus` (16, 2012): nothing new since 2012 |
| Broadcom Symantec Endpoint Protection | `a:symantec:endpoint_protection` (71, 2020) | `a:broadcom:symantec_endpoint_protection` (3, 2022) | `a:symantec:endpoint_protection_manager` (41, 2020): the management server, a separate program |
| Trend Micro Apex One | `a:trendmicro:apex_one` (180, 2026) | – | `a:trendmicro:officescan` (71, 2021): the product before Apex One, with its own numbers |
| Sophos Intercept X | none | – | `a:sophos:intercept_x` (2, 2021): 2 entries, with the numbers of different parts of the product; `a:sophos:intercept_x_endpoint` (2, 2021): the same |
| Avast Antivirus | none | – | `a:avast:antivirus` (32, 2025): mixes program versions (25.3) and virus-list numbers (24092400) in one field: false alarms for everybody |
| Fortinet FortiOS | `o:fortinet:fortios` (276, 2026) | `a:fortinet:fortios` (1, 2017) | `a:fortinet:fortios-6k7k` (2, 2023): the edition for the large FortiGate 6000/7000; its 2 entries are in the main list too |
| SonicWall SonicOS | `o:sonicwall:sonicos` (69, 2026) | `o:sonicwall:tz670_firmware` (4, 2022) | `o:sonicwall:sonicosv` (19, 2022): the virtual firewall; its one entry not in the main list (CVE-2018-3639, the processor flaw) names no version; `o:sonicwall:tz300p_firmware` (4, 2022): the same four entries as tz670_firmware, which was added |
| Palo Alto Networks PAN-OS | `o:paloaltonetworks:pan-os` (239, 2026) | – | – |
| Netgate pfSense | `a:netgate:pfsense` (49, 2024), `a:pfsense:pfsense` (38, 2026), `a:netgate:pfsense_plus` (10, 2024) | `a:netgate:pfsense_ce` (4, 2024), `a:bsdperimeter:pfsense` (2, 2010), `a:bsd_perimeter:pfsense` (1, 2008) | `a:pfsense:pfsense_plus` (1, 2022): its one entry is in the main list too |
| MikroTik RouterOS | `o:mikrotik:routeros` (87, 2026) | `a:mikrotik:routeros` (1, 2018), `o:mikrotik:router_firmware` (2, 2018), `o:mikrotik:routerboard` (1, 2017) | – |
| Oracle MySQL | `a:oracle:mysql` (1328, 2026), `a:oracle:mysql_server` (397, 2026) | `a:mysql:mysql` (92, 2017), `a:mysql:community_server` (4, 2007), `a:mysql:mysql_community_server` (2, 2012), `a:mysql:mysql_server` (2, 2012) | `a:oracle:mysql_cluster` (175, 2026): MySQL NDB Cluster, a separate product |
| Microsoft SQL Server | `a:microsoft:sql_server` (107, 2024) | – | `o:microsoft:sql_server` (1, 2018): one entry without a version; `a:microsoft:sql_server_2008` (1, 2012): one old name for a year already asked |
| PostgreSQL | `a:postgresql:postgresql` (212, 2026) | – | – |
| MariaDB | `a:mariadb:mariadb` (430, 2026) | – | – |
| MongoDB | `a:mongodb:mongodb` (199, 2026) | – | – |
| Oracle Database | `a:oracle:database_server` (544, 2026), `a:oracle:database` (66, 2023) | `a:oracle:database_11g` (14, 2009), `a:oracle:database_10g` (37, 2009), `a:oracle:database_9i` (25, 2009) | `a:oracle:oracle_database` (3, 2008): its 3 entries are in the main list too |
| Redis | `a:redis:redis` (46, 2026), `a:redislabs:redis` (22, 2021) | – | – |
| Elasticsearch | `a:elastic:elasticsearch` (92, 2026) | `a:elasticsearch:elasticsearch` (4, 2015) | `a:elastic:elasticsearch_x-pack` (2, 2018): a separate add-on at the time of its 2 entries |
| phpMyAdmin | `a:phpmyadmin:phpmyadmin` (277, 2026) | – | – |
| Apache HTTP Server | `a:apache:http_server` (351, 2026) | – | – |
| F5 nginx | `a:f5:nginx` (41, 2025), `a:f5:nginx_open_source` (39, 2026) | – | `a:nginx:nginx` (2, 2009): the same product; its 2 entries are in the main list too; `a:f5:nginx_plus` (41, 2026): NGINX Plus, the paid edition with other numbers (R33) |
| PHP Group PHP | `a:php:php` (740, 2026) | `a:php_group:php` (3, 2006) | – |
| Microsoft Internet Information Services | `a:microsoft:internet_information_services` (91, 2017) | `a:microsoft:internet_information_server` (107, 2010) | – |
| Apache Tomcat | `a:apache:tomcat` (274, 2026) | – | – |
| Apache Log4j | `a:apache:log4j` (20, 2026) | – | – |
| OpenSSL | `a:openssl:openssl` (322, 2026) | – | – |
| Oracle Java (JRE) | `a:oracle:jre` (856, 2026), `a:oracle:jdk` (844, 2026) | `a:oracle:java_se` (6, 2022), `a:sun:jre` (423, 2013), `a:sun:jdk` (392, 2013), `a:sun:java_se` (14, 2009) | – |
| Python Software Foundation Python | `a:python:python` (143, 2026) | `a:python_software_foundation:python` (2, 2008) | – |
| OpenJS Foundation Node.js | `a:nodejs:node.js` (187, 2026) | `a:nodejs:nodejs` (3, 2014), `a:joyent:node.js` (2, 2014) | – |
| cPanel | `a:cpanel:cpanel` (420, 2026) | `a:cpanel:whm` (5, 2026), `a:cpanel:webhost_manager` (5, 2012) | – |
| Webmin | `a:webmin:webmin` (96, 2026) | `a:gentoo:webmin` (5, 2012) | – |
| Roundcube Webmail | `a:roundcube:webmail` (113, 2026) | `a:roundcube:roundcube_webmail` (7, 2016), `a:roundcube:roundcube` (1, 2021) | – |
| Squid | `a:squid-cache:squid` (111, 2026) | `a:squid:squid` (37, 2009), `a:squid:squid_web_proxy` (2, 2001), `a:squid:squid_web_proxy_cache` (2, 2009) | – |
| Jenkins | `a:jenkins:jenkins` (294, 2026) | – | – |
| GitLab | `a:gitlab:gitlab` (1570, 2026) | – | – |
| Grafana Labs Grafana | `a:grafana:grafana` (104, 2026) | – | – |
| VMware ESXi | `o:vmware:esxi` (117, 2026), `a:vmware:esxi` (23, 2011) | – | `o:vmware:esx` (63, 2014): ESX, the older product that ended with 4.1; `a:vmware:esx_server` (8, 2010): the same |
| Synology DiskStation Manager | `o:synology:diskstation_manager` (94, 2025) | `a:synology:diskstation_manager` (5, 2022) | `o:synology:diskstation_manager_unified_controller` (17, 2024): DSM UC, for other machines; its entries are in the main list too |
| QNAP QTS | `o:qnap:qts` (283, 2026) | – | `o:qnap:quts_hero` (234, 2026): QuTS hero, another system with other numbers (h5.2); `a:qnap:qts` (5, 2021): the same product; its 5 entries are in the main list too |
| WordPress | `a:wordpress:wordpress` (357, 2026) | – | – |
| WooCommerce | `a:woocommerce:woocommerce` (16, 2025) | `a:automattic:woocommerce` (3, 2024), `a:woothemes:woocommerce` (1, 2015) | – |
| Drupal | `a:drupal:drupal` (282, 2026) | – | – |
| Joomla! | `a:joomla:joomla\!` (340, 2026) | `a:joomla:joomla` (81, 2009) | – |
| Adobe Magento Open Source | `a:adobe:magento_open_source` (32, 2023), `a:magento:magento` (221, 2022), `a:adobe:magento` (200, 2026) | `a:adobe:commerce` (223, 2026), `a:adobe:magento_commerce` (2, 2022), `a:magentocommerce:magento` (2, 2012) | `a:magento:magento2` (1, 2016): one entry from 2016 without a version; `a:openmage:magento` (18, 2026): OpenMage, a separate continuation of Magento 1 |
| PrestaShop | `a:prestashop:prestashop` (93, 2026) | – | – |
| OpenCart | `a:opencart:opencart` (39, 2026) | `a:simple_machines:opencart` (1, 2008) | – |
| Moodle | `a:moodle:moodle` (651, 2026) | – | – |
| Progress MOVEit Transfer | `a:progress:moveit_transfer` (49, 2026) | `a:ipswitch:moveit_transfer` (3, 2019), `a:ipswitch:moveit_transfer_2017` (1, 2017), `a:ipswitch:moveit_dmz` (5, 2017), `a:ipswitch:moveit` (1, 2018) | `a:moveit:moveit` (1, 2023): robot software with the same name; `a:progress:moveit_cloud` (1, 2023): the version Progress runs itself |
| Citrix NetScaler ADC | `a:citrix:netscaler_application_delivery_controller` (34, 2026), `a:citrix:application_delivery_controller` (4, 2023), `o:citrix:application_delivery_controller_firmware` (30, 2022), `o:citrix:netscaler_application_delivery_controller_firmware` (28, 2019) | `o:citrix:netscaler_gateway_firmware` (31, 2020), `a:citrix:gateway` (19, 2023), `o:citrix:gateway_firmware` (14, 2022), `a:citrix:netscaler` (10, 2018), `a:citrix:netscaler_application_delivery_controller_firmware` (1, 2017) | `o:citrix:netscaler_firmware` (2, 2013): 2 entries from 2013 without a version; `a:citrix:netscaler_gateway` (41, 2026): the same software; its entries are in the main list too |
| Atlassian Confluence Data Center | `a:atlassian:confluence_data_center` (39, 2026), `a:atlassian:confluence_server` (49, 2025), `a:atlassian:confluence` (19, 2020) | – | – |
| Atlassian Jira Software | `a:atlassian:jira_software_data_center` (39, 2021), `a:atlassian:jira_data_center` (80, 2026), `a:atlassian:jira_server` (135, 2025), `a:atlassian:jira` (142, 2021) | – | `a:atlassian:jira_server_and_data_center` (1, 2021): its one entry is in the main list too; `a:atlassian:jira_service_management` (17, 2026): another product |
| Microsoft Windows Server 2016 | `o:microsoft:windows_server_2016` (7518, 2026) | – | – |
| Microsoft Windows Server 2019 | `o:microsoft:windows_server_2019` (7740, 2026) | – | – |
| Microsoft Windows Server 2022 | `o:microsoft:windows_server_2022` (6299, 2026) | – | – |
| Microsoft Windows Server 2025 | `o:microsoft:windows_server_2025` (5082, 2026) | – | – |
| Microsoft Windows 10 | none | – | – |
| Microsoft Windows 11 | none | – | `o:microsoft:windows_11` (573, 2023): entries from 2021 to 2023 that name only the release (22H2), not the build; both releases have ended |
| Microsoft Windows 7 | none | – | – |
| Microsoft Windows 8.1 | none | – | – |
| Microsoft Windows Server 2008 | none | – | – |
| Microsoft Windows Server 2012 | none | – | – |
| CentOS | none | – | – |
| Apple iPadOS | `o:apple:ipados` (2566, 2026) | `o:apple:ipad_os` (89, 2025) | – |
| Rocky Enterprise Software Foundation Rocky Linux | `o:rockylinux:rocky_linux` | – | `o:resf:rocky_linux` (1, 2021): the name NVD really uses, with one entry. Linux systems are never matched by version: CRQ says "can't check" |
| AlmaLinux | `o:almalinux:almalinux` (6, 2024) | – | – |
| Linux Mint | none | – | – |
| Proxmox Virtual Environment | `a:proxmox:virtual_environment` (8, 2025) | – | – |
| Zoho ManageEngine ServiceDesk Plus | `a:zohocorp:manageengine_servicedesk_plus` (50, 2024) | `a:manageengine:servicedesk_plus` (10, 2015), `a:zohocorp:servicedesk_plus` (5, 2019) | `a:zohocorp:manageengine_servicedesk_plus_msp` (26, 2025): the MSP edition, sold and numbered separately |
| Apache OpenOffice | `a:apache:openoffice` (72, 2026) | `a:apache:openoffice.org` (4, 2012), `a:openoffice:openoffice` (16, 2008), `a:openoffice:openoffice.org` (14, 2010), `a:sun:openoffice.org` (5, 2012) | – |
| SAP Business One | none | – | `a:sap:business_one` (31, 2026): every entry says "10.0" and never which patch fixed it: every SAP Business One would be "affected" for ever |
| Gofrugal RetailEasy | none | – | – |
| Shopware | `a:shopware:shopware` (67, 2026) | – | – |
| Ghost Foundation Ghost | `a:ghost:ghost` (30, 2026) | – | – |
| Chamilo LMS | `a:chamilo:chamilo_lms` (122, 2026) | `a:chamilo:chamilo` (26, 2023) | – |
| MediaWiki | `a:mediawiki:mediawiki` (417, 2026) | – | – |
| Nextcloud Server | `a:nextcloud:nextcloud_server` (189, 2026) | `a:nextcloud:server` (2, 2021) | – |
| ownCloud Server | `a:owncloud:owncloud` (116, 2022), `a:owncloud:owncloud_server` (108, 2023) | – | `a:owncloud:graph_api` (1, 2023): an app inside ownCloud with its own numbers (0.2.0). CVE-2023-49103 (attacked) is listed only there, so CRQ cannot tell from the ownCloud version |
| Seafile Server | `a:seafile:seafile_server` (4, 2026), `a:seafile:seafile` (6, 2025) | – | – |
| Discourse | `a:discourse:discourse` (263, 2026) | – | – |
| phpBB | `a:phpbb:phpbb` (38, 2026) | `a:phpbb_group:phpbb` (81, 2007) | – |
| Gitea | `a:gitea:gitea` (81, 2026) | – | – |
| JetBrains TeamCity | `a:jetbrains:teamcity` (387, 2026) | – | – |
| Zabbix | `a:zabbix:zabbix` (115, 2026) | `a:zabbix:zabbix_server` (2, 2023) | `a:zabbix:zabbix-agent` (1, 2023): the agent, a separate program; `a:zabbix:zabbix-agent2` (4, 2023): the same |
| Elastic Kibana | `a:elastic:kibana` (189, 2026) | `a:elasticsearch:kibana` (3, 2020) | `a:elastic:kibana_x-pack` (2, 2018): a separate add-on at the time of its 2 entries |
| Adminer | `a:adminer:adminer` (7, 2026) | – | `a:adminerevo:adminerevo` (3, 2023): a separate continuation of Adminer |
| osTicket | `a:osticket:osticket` (8, 2025) | `a:enhancesoft:osticket` (45, 2026) | – |
| SuiteCRM | `a:salesagility:suitecrm` (105, 2025) | `a:suitecrm:suitecrm` (50, 2026) | – |
| Matomo | `a:matomo:matomo` (22, 2023) | – | `a:piwik:piwik` (1, 2010): the same product under its old name; its one entry is in the main list too |
| Redmine | `a:redmine:redmine` (50, 2023) | – | – |
| OpenProject | `a:openproject:openproject` (37, 2026) | – | – |
| 8x8 Jitsi Meet | `a:jitsi:jitsi_meet` | `a:8x8:jitsi_meet` (5, 2024) | `a:jitsi:jitsi_meet`: the name CRQ used before; it does not exist in NVD; `a:jitsi:meet` (2, 2021): 2 entries about the Docker image and a Moodle plug-in; `a:jitsi:jitsi` (3, 2022): Jitsi Desktop, another program |
| n8n | `a:n8n:n8n` (179, 2026) | – | – |
| Vaultwarden | `a:dani-garcia:vaultwarden` (20, 2026) | – | – |
| Plesk | `a:plesk:plesk` (5, 2025), `a:plesk:obsidian` (4, 2023) | `a:parallels:parallels_plesk_panel` (42, 2019), `a:swsoft:plesk` (6, 2007), `a:parallels:plesk` (1, 2008), `a:plesk:onyx` (2, 2023), `a:webpros:plesk_obsidian` (1, 2025) | – |
| Eclipse Jetty | `a:eclipse:jetty` (52, 2026) | `a:mortbay:jetty` (11, 2011), `a:mortbay_jetty:jetty` (4, 2007), `a:jetty:jetty` (3, 2006), `a:jetty:jetty_http_server` (4, 2006) | – |
| Caddy | `a:caddyserver:caddy` (20, 2026) | – | `a:caddy_project:caddy` (1, 2017): something else with the same name (a TYPO3 extension) |
| Microsoft .NET | `a:microsoft:.net` (159, 2026) | `a:microsoft:.net_core` (32, 2022), `a:microsoft:asp.net_core` (42, 2026) | – |
| Microsoft .NET Framework | `a:microsoft:.net_framework` (212, 2026) | – | – |
| SQLite | `a:sqlite:sqlite` (76, 2026) | – | – |
| RustDesk | `a:rustdesk:rustdesk` (10, 2026) | – | – |
| Sophos Firewall | `o:sophos:sfos` (8, 2022) | `o:sophos:firewall_firmware` (10, 2025), `a:sophos:firewall` (2, 2023), `o:sophos:xg_firewall_firmware` (9, 2022) | `o:sophos:cyberoamos` (2, 2020): Cyberoam: the older firewall Sophos replaced, with its own version numbers; `a:sophos:unified_threat_management` (4, 2022): Sophos UTM: another product, in CRQ as Sophos UTM |
| Sophos UTM | none | `a:sophos:unified_threat_management` (4, 2022), `a:sophos:unified_threat_management_software` (9, 2016), `a:sophos:unified_threat_management_up2date` (2, 2021) | – |
| Cisco IOS | `o:cisco:ios` (617, 2026) | `a:cisco:ios` (3, 2021) | – |
| Cisco IOS XE | `o:cisco:ios_xe` (561, 2026) | `a:cisco:ios_xe` (6, 2022) | `o:cisco:ios_xe_sd-wan` (26, 2025): the separate SD-WAN image |
| OPNsense | `a:opnsense:opnsense` (36, 2026) | `a:opnsense_project:opnsense` (1, 2017) | – |
| TP-Link router | none | – | `o:tp-link:*_firmware`: one name per router model |
| TP-Link Omada Controller | `a:tp-link:omada_controller` (3, 2025), `a:tp-link:omada_software_controller` (1, 2021) | `o:tp-link:omada_controller` (3, 2025), `a:tp-link:eap_controller` (6, 2018) | – |
| D-Link router | none | – | `o:dlink:*_firmware`: one name per router model |
| Netgear router | none | – | `o:netgear:*_firmware`: one name per router model |
| Ubiquiti UniFi Network | `a:ui:unifi_network_application` (9, 2026), `a:ui:unifi_controller` (5, 2020) | `a:ui:unifi_network_controller` (1, 2021), `o:ui:unifi_controller_firmware` (1, 2020) | `a:ui:unifi_os_server` (10, 2026): UniFi OS Server, a separate product (3 attacked problems in 2026). It is not in the catalogue |
| Juniper Junos OS | `o:juniper:junos` (793, 2026) | – | – |
| Western Digital My Cloud OS | none | – | `o:westerndigital:my_cloud_os` (18, 2023): CVE-2025-30247 (before 5.31.108, run commands without a login) is in NVD without a product name: CRQ would say "nothing found" for a NAS with that hole. Stays "can't check" |
| Veeam Backup & Replication | `a:veeam:veeam_backup_\&_replication` (42, 2026) | – | `a:veeam:backup` (1, 2025): backup for other systems, with other numbers; `a:veeam:veeam` (1, 2022): the Windows agent |
| Hikvision CCTV / NVR | none | – | `o:hikvision:*_firmware`: one name per camera model; CRQ doesn't ask for the model |
| CP Plus CCTV / DVR | none | – | `o:cpplusworld:*_firmware`: one name per model |
| McAfee Total Protection | none | – | `a:mcafee:total_protection` (26, 2023): nothing new since 2023; a clean result would prove nothing |
| Net Protector Antivirus | none | – | – |
| Microsoft Internet Explorer | `a:microsoft:internet_explorer` (1635, 2021) | `a:microsoft:ie` (200, 2012) | – |
| FileZilla Server | `a:filezilla-project:filezilla_server` (7, 2015) | `a:filezilla:filezilla_server` (1, 2006) | `a:filezilla:filezilla_server_terminal` (1, 2005): a tool of 2005 |
| Docker Engine | `a:docker:engine` (6, 2026), `a:docker:docker` (37, 2022), `a:mobyproject:moby` (21, 2026) | – | `a:docker:cs_engine` (2, 2014): its entries are in the main list too |
| Hospital / clinic Clinic/Hospital software (custom) | none | – | – |
| Your own company Custom software (made for us) | none | – | – |

Names added: 126. Windows and Windows Server have one NVD name per release, chosen by the build number (app/intel/editions.py); cloud services are never
matched by version and are left out of the table. Tally, BUSY, Marg, Vyapar, Gofrugal and Net Protector have no entry in NVD at all: CRQ says it can't check them.
