FROM php:8.2-apache
ARG FLAG=RCPISS{d0ubl3_tr4v3rs4l}
COPY index.php /var/www/html/
COPY pages/ /var/www/html/pages/
RUN echo "${FLAG}" > /flag.txt
