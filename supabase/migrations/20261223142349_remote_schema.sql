ALTER DEFAULT PRIVILEGES FOR ROLE "postgres" IN SCHEMA "public" REVOKE ALL ON SEQUENCES FROM "anon";

ALTER DEFAULT PRIVILEGES FOR ROLE "postgres" IN SCHEMA "public" REVOKE ALL ON SEQUENCES FROM "authenticated";

ALTER DEFAULT PRIVILEGES FOR ROLE "postgres" IN SCHEMA "public" REVOKE ALL ON SEQUENCES FROM "service_role";

ALTER DEFAULT PRIVILEGES FOR ROLE "postgres" IN SCHEMA "public" REVOKE ALL ON FUNCTIONS FROM "anon";

ALTER DEFAULT PRIVILEGES FOR ROLE "postgres" IN SCHEMA "public" REVOKE ALL ON FUNCTIONS FROM "authenticated";

ALTER DEFAULT PRIVILEGES FOR ROLE "postgres" IN SCHEMA "public" REVOKE ALL ON FUNCTIONS FROM "service_role";

ALTER DEFAULT PRIVILEGES FOR ROLE "postgres" IN SCHEMA "public" REVOKE ALL ON TABLES FROM "anon";

ALTER DEFAULT PRIVILEGES FOR ROLE "postgres" IN SCHEMA "public" REVOKE ALL ON TABLES FROM "authenticated";

ALTER DEFAULT PRIVILEGES FOR ROLE "postgres" IN SCHEMA "public" REVOKE ALL ON TABLES FROM "service_role";

CREATE TABLE "public"."dishes" (
  "id"            character varying(10)  NOT NULL,
  "restaurant_id" character varying(10)  NOT NULL,
  "name"          character varying(200) NOT NULL,
  "veg_type"      character varying(20)  NOT NULL,
  "jain_friendly" boolean                NOT NULL,
  "spice_level"   integer                NOT NULL,
  "allergens"     json                   NOT NULL,
  "price"         integer                NOT NULL,
  "prep_minutes"  integer                NOT NULL,
  "rating"        double precision       NOT NULL,
  CONSTRAINT "dishes_pkey" PRIMARY KEY (id)
);

CREATE TABLE "public"."restaurants" (
  "id"          character varying(10)  NOT NULL,
  "name"        character varying(200) NOT NULL,
  "city"        character varying(100) NOT NULL,
  "cuisine"     character varying(100) NOT NULL,
  "description" text,
  "lat"         double precision       NOT NULL,
  "lng"         double precision       NOT NULL,
  "rating"      double precision       NOT NULL,
  "open_hours"  character varying(50)  NOT NULL,
  "is_open"     boolean                NOT NULL,
  "price_band"  integer                NOT NULL,
  CONSTRAINT "restaurants_pkey" PRIMARY KEY (id)
);

ALTER TABLE "public"."dishes"
  ADD CONSTRAINT "dishes_restaurant_id_fkey" FOREIGN KEY (restaurant_id) REFERENCES public.restaurants(id) ON DELETE CASCADE;

CREATE INDEX ix_dishes_jain_friendly ON public.dishes USING btree (jain_friendly);

CREATE INDEX ix_dishes_price ON public.dishes USING btree (price);

CREATE INDEX ix_dishes_restaurant_id ON public.dishes USING btree (restaurant_id);

CREATE INDEX ix_dishes_veg_type ON public.dishes USING btree (veg_type);

CREATE INDEX ix_restaurants_city ON public.restaurants USING btree (city);

CREATE INDEX ix_restaurants_cuisine ON public.restaurants USING btree (cuisine);

CREATE INDEX ix_restaurants_is_open ON public.restaurants USING btree (is_open);

REVOKE ALL ON TABLE "public"."dishes" FROM "anon";

GRANT MAINTAIN, REFERENCES, TRIGGER, TRUNCATE ON TABLE "public"."dishes" TO "anon";

REVOKE ALL ON TABLE "public"."dishes" FROM "authenticated";

GRANT MAINTAIN, REFERENCES, TRIGGER, TRUNCATE ON TABLE "public"."dishes" TO "authenticated";

REVOKE ALL ON TABLE "public"."dishes" FROM "postgres";

GRANT DELETE, INSERT, MAINTAIN, REFERENCES, SELECT, TRIGGER, TRUNCATE, UPDATE ON TABLE "public"."dishes" TO "postgres";

REVOKE ALL ON TABLE "public"."dishes" FROM "service_role";

GRANT MAINTAIN, REFERENCES, TRIGGER, TRUNCATE ON TABLE "public"."dishes" TO "service_role";

REVOKE ALL ON TABLE "public"."restaurants" FROM "anon";

GRANT MAINTAIN, REFERENCES, TRIGGER, TRUNCATE ON TABLE "public"."restaurants" TO "anon";

REVOKE ALL ON TABLE "public"."restaurants" FROM "authenticated";

GRANT MAINTAIN, REFERENCES, TRIGGER, TRUNCATE ON TABLE "public"."restaurants" TO "authenticated";

REVOKE ALL ON TABLE "public"."restaurants" FROM "postgres";

GRANT DELETE, INSERT, MAINTAIN, REFERENCES, SELECT, TRIGGER, TRUNCATE, UPDATE ON TABLE "public"."restaurants" TO "postgres";

REVOKE ALL ON TABLE "public"."restaurants" FROM "service_role";

GRANT MAINTAIN, REFERENCES, TRIGGER, TRUNCATE ON TABLE "public"."restaurants" TO "service_role";

ALTER DEFAULT PRIVILEGES FOR ROLE "postgres" IN SCHEMA "public" GRANT MAINTAIN, REFERENCES, TRIGGER, TRUNCATE ON TABLES TO "anon";

ALTER DEFAULT PRIVILEGES FOR ROLE "postgres" IN SCHEMA "public" GRANT MAINTAIN, REFERENCES, TRIGGER, TRUNCATE ON TABLES TO "authenticated";

ALTER DEFAULT PRIVILEGES FOR ROLE "postgres" IN SCHEMA "public" GRANT MAINTAIN, REFERENCES, TRIGGER, TRUNCATE ON TABLES TO "service_role";

